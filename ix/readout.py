"""Short, local answers from a single validated Minecraft observation."""


def _name(identifier):
    return identifier.replace("_", " ").capitalize()


def _distance(blocks):
    if blocks < .1:
        return "under 0.1 blocks"
    return "1 block" if round(blocks, 1) == 1 else f"{blocks:.1f} blocks"


def describe(signals, target):
    if target == "world":
        minutes = (360 + signals["dayTime"] * 60 // 1000) % 1440
        weather = {"clear":"Clear skies", "rain":"Raining", "thunder":"Thunderstorm"}[signals["weather"]]
        return f"Overworld time {minutes//60:02}:{minutes%60:02} · {weather}"
    if target == "direction":
        state = ("Flying" if signals["flying"] else "In water" if signals["inWater"] else
                 "Crouching" if signals["crouching"] else "Sprinting" if signals["sprinting"] else
                 "Moving" if signals["speed"] > .05 else "Still")
        return f"{_name(signals['dimension'])} · Facing {signals['bearing']} · {state}"
    supplies = signals.get("supplies", {})
    if target == "supplies":
        return " · ".join(f"{'Free slots' if k == 'freeSlots' else _name(k)} {v}"
                          for k, v in supplies.items())
    if target in supplies:
        label = "Free inventory slots" if target == "freeSlots" else _name(target)
        return f"{label} · {supplies[target]}"
    if target == "player":
        parts = []
        if signals["inLava"]:
            parts.append("In lava")
        elif signals["inWater"]:
            parts.append("In water")
        if signals["onFire"]:
            parts.append("On fire")
        if signals["air"] < signals["maxAir"]:
            parts.append(f"Air {max(0, signals['air'])}/{signals['maxAir']}")
        parts.extend((f"Health {signals['health']:g}/{signals['maxHealth']:g}",
                      f"Food {signals['food']}/20", f"Armor {signals['armor']}",
                      f"Facing {signals['bearing']}"))
        return " · ".join(parts)

    if target == "held":
        slot = f"Slot {signals['slot']}"
        if signals["held"] == "air":
            return f"Empty hand · {slot}"
        item = _name(signals["held"])
        if signals["count"] > 1:
            item += f" ×{signals['count']}"
        durability = signals["durability"]
        if durability:
            item += f" · Durability {durability['remaining']}/{durability['max']}"
        return f"{item} · {slot}"

    if target == "scene":
        # Crosshair and walking direction are different, especially when
        # looking up. Never label a nearby animal as the selected target.
        hit = signals["crosshair"]
        if hit:
            first = describe(signals, "focus")
        elif signals["entities"]:
            first = describe({"entities": signals["entities"][:1]}, "nearby")
        else:
            first = "Nothing under the crosshair"
        if hit and signals["ahead"]["kind"] in {"unknown", "clear", "blocked"}:
            return first
        return f"{first}   ·   {describe(signals, 'ahead')}"

    if target == "focus":
        hit = signals["crosshair"]
        if not hit:
            return "No target in reach under the crosshair"
        return f"{_name(hit['id'])} · {_distance(hit['distance'])} away"

    if target == "ahead":
        ahead = signals["ahead"]
        kind = ahead["kind"]
        if kind == "unknown":
            return "I can't check the ground ahead"
        distance = _distance(ahead["distance"])
        if kind == "clear":
            return f"No terrain obstacle detected in the next {distance}"
        label = "Obstacle" if kind == "blocked" else kind.capitalize()
        if kind in {"blocked", "hazard"} and ahead["id"] != "air":
            label += f" ({ahead['id'].replace('_', ' ')})"
        return f"{label} · {distance} ahead"

    if target == "nearby":
        entities = signals["entities"]
        if not entities:
            return "No nearby creatures detected in view"
        sides = {"left": "on the left", "center": "ahead", "right": "on the right"}
        return " · ".join(f"{_name(e['id'])} {sides[e['side']]}, {_distance(e['distance'])}"
                          for e in entities)

    raise ValueError("Unknown status question")
