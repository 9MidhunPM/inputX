"""Offline test of the supplied contracts and examples. Standard library, Python 3.10+.
This is a small fixture checker, not a full JSON Schema engine or a live input policy.
"""
from pathlib import Path
import json
import re

ROOT = Path(__file__).resolve().parents[1]


def check(value, message):
    if not value:
        raise ValueError(message)


def unique_object(pairs):
    out = {}
    for key, value in pairs:
        check(key not in out, f"duplicate property {key}")
        out[key] = value
    return out


def load(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8"),
                      object_pairs_hook=unique_object)


def validate(value, spec, path="$"):
    expected = {"object": dict, "string": str, "boolean": bool,
                "array": list, "integer": int}[spec["type"]]
    check(type(value) is expected, f"{path} type")
    if "enum" in spec:
        check(value in spec["enum"], f"{path} enum")
    if "const" in spec:
        check(value == spec["const"], f"{path} const")
    if expected is dict:
        props = spec["properties"]
        check(spec["additionalProperties"] is False, f"{path} open schema")
        check(set(spec["required"]) == set(props) == set(value), f"{path} keys")
        for key, item in value.items():
            validate(item, props[key], f"{path}.{key}")
    elif expected is list:
        check(spec.get("minItems", 0) <= len(value) <= spec.get("maxItems", 2**31),
              f"{path} length")
        for i, item in enumerate(value):
            validate(item, spec["items"], f"{path}[{i}]")
    elif expected is str:
        check(spec.get("minLength", 0) <= len(value) <= spec.get("maxLength", 2**31),
              f"{path} length")
        if "pattern" in spec:
            check(re.fullmatch(spec["pattern"], value), f"{path} pattern")
    elif expected is int:
        check(spec.get("minimum", -2**31) <= value <= spec.get("maximum", 2**31),
              f"{path} range")


def classify(proposal, schema, ids):
    try:
        validate(proposal, schema)
    except ValueError:
        return "reject"
    if not proposal["message"].strip() or len(proposal["message"]) > 160:
        return "reject"
    if len(proposal["evidence"]) > 120:
        return "reject"
    if proposal["kind"] == "suggest":
        if proposal["action_id"] in ids and proposal["evidence"].strip():
            return "preview"
        return "reject"
    return "display" if proposal["action_id"] == "" else "reject"


def main():
    for name in ("discovery", "suggestion", "profile", "board"):
        validate(load(f"examples/{name}.json"), load(f"contracts/{name}.schema.json"))
    profile = load("examples/profile.json")
    actions = profile["actions"]
    ids = {a["id"] for a in actions if a["verified"]}
    check(len(ids) == len(actions), "demo fixture IDs")
    labels = {a["label"]: a["binding"]["code"] for a in actions}
    rows = load("examples/discovery.json")["rows"]
    check(labels == {r["label"]: r["binding_text"] for r in rows
                     if r["status"] == "visible"}, "unreviewed rows crossed into profile")
    for action in actions:
        b = action["binding"]
        valid_tap = b["mode"] == "tap" and b["duration_ms"] == 0
        valid_hold = (b["mode"] == "hold" and 50 <= b["duration_ms"] <= 750
                      and not b["code"].startswith("Mouse"))
        check(valid_tap or valid_hold, "bad action duration")
    tiles = load("examples/board.json")["tiles"]
    slots = [t["slot"] for t in tiles if t["slot"] != "custom"]
    check(len(tiles) == len(ids) and {t["action_id"] for t in tiles} == ids, "board IDs")
    check(len(slots) == len(set(slots)), "duplicate semantic slots")
    cases = load("examples/cases.json")
    schema = load("contracts/suggestion.schema.json")
    for row in cases:
        actual = classify(row["proposal"], schema, ids)
        check(actual == row["expected"], f"{row['case']} gave {actual}")
    check((ROOT / "tools/InputLab.html").is_file(), "missing fixture")
    print(f"OK: 4 schema/example pairs, {len(cases)} suggestion cases, fixture present")
    print("This check sent no input, started no app and made no API calls.")


if __name__ == "__main__":
    main()
