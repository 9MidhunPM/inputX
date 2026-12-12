from dataclasses import dataclass
from pathlib import Path
import re
import tomllib

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "minecraft.toml"
ACTIONS = ("jump", "forward", "back", "inventory")
KEY = re.compile(r"[a-z0-9]|space|Left|Right|Up|Down|Shift_[LR]|Control_[LR]|Alt_[LR]")
NAMES = {"left": "Left", "right": "Right", "up": "Up", "down": "Down",
         "left.shift": "Shift_L", "right.shift": "Shift_R",
         "left.control": "Control_L", "right.control": "Control_R",
         "left.alt": "Alt_L", "right.alt": "Alt_R"}


@dataclass(frozen=True)
class Profile:
    keys: dict[str, str]
    sensitivity: float
    invert: tuple[int, int]
    pause: bool
    backend: str
    turn: float
    look: float
    fov: float
    use: str = "key.mouse.right"
    hotbar: tuple[str,...] = tuple("123456789")

    strafe: tuple[str,str] = ("a", "d")

    @classmethod
    def read(cls, path=CONFIG):
        config = tomllib.loads(path.read_text())
        options = Path(config["options"]).expanduser()
        data = dict(line.split(":", 1) for line in options.read_text().splitlines() if ":" in line)
        overrides = config.get("bindings", {})
        if set(overrides) - set(ACTIONS) - {"use", "left", "right"}:
            raise ValueError("Unrecognized binding in minecraft.toml")
        keys = {}
        for name in ACTIONS:
            key = overrides.get(name, data.get("key_key." + name, "")).removeprefix("key.keyboard.")
            key = NAMES.get(key, key)
            if not KEY.fullmatch(key):
                raise ValueError(f"Unsupported or missing {name} binding. Check minecraft.toml.")
            keys[name] = key
        if len(set(keys.values())) != len(keys):
            raise ValueError("Duplicate Minecraft control bindings")
        camera = config.get("camera", {})
        backend = camera.get("backend", "wayland")
        sensitivity = float(data.get("mouseSensitivity", "0.5"))
        turn, look = float(camera.get("turn_degrees", 28)), float(camera.get("look_degrees", 15))
        fov = 70 + 40 * float(data.get("fov", "0"))
        if backend not in ("wayland", "uinput") or not 0 <= sensitivity <= 1 or not 30 <= fov <= 110:
            raise ValueError("Invalid Minecraft camera settings")
        if not 1 <= turn <= 90 or not 1 <= look <= 60:
            raise ValueError("Camera step out of range")
        invert = tuple(-1 if data.get("invert" + axis + "Mouse") == "true" else 1 for axis in "XY")
        use = overrides.get("use", data.get("key_key.use", "")).removeprefix("key.keyboard.")
        use = NAMES.get(use, use)
        hotbar = tuple(data.get(f"key_key.hotbar.{i}", str(i)).removeprefix("key.keyboard.")
                       for i in range(1,10))
        strafe = []
        for name, default in (("left", "a"), ("right", "d")):
            key = overrides.get(name, data.get("key_key."+name, default)).removeprefix("key.keyboard.")
            key = NAMES.get(key, key)
            if not KEY.fullmatch(key) or key in keys.values() or key in strafe:
                raise ValueError("Check Minecraft sidestep controls")
            strafe.append(key)
        return cls(keys, sensitivity, invert, data.get("pauseOnLostFocus") != "false", backend, turn, look, fov, use, hotbar, tuple(strafe))
