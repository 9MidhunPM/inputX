"""Per-command observation, local preview and closed-loop visual control."""
from PIL import ImageDraw, ImageFont
from .luna import Perception
from .profile import ROOT


def preview(image, target, subject, path=ROOT / ".local" / "preview.png"):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    frame = image.copy()
    draw = ImageDraw.Draw(frame)
    w, h = frame.size
    x, y = map(round, target.aim)
    fx, fy = map(round, target.foot)
    line = max(2, w // 500)
    draw.rectangle(target.box, outline="#76ffb0", width=line)
    draw.line((w//2, h//2, x, y), fill="#ffd861", width=line)
    draw.ellipse((x-9, y-9, x+9, y+9), outline="#ffd861", width=line)
    draw.ellipse((fx-5, fy-5, fx+5, fy+5), fill="#76ffb0")
    font = ImageFont.load_default(size=max(14, w//68))
    label = f"{subject.upper()}   Aim ({x}, {y})    Base ({fx}, {fy})    Error ({x-w//2:+}, {y-h//2:+})"
    _, _, width, height = draw.textbbox((0, 0), label, font=font)
    draw.rounded_rectangle((14,14,40+width,40+height), radius=9, fill="#0d1719")
    draw.text((27,27), label, font=font, fill="#f3fff9")
    tmp = path.with_suffix(".tmp")
    frame.save(tmp, "PNG", compress_level=1)
    tmp.replace(path)
    print("Target preview", path, flush=True)


def perform(session, cmd, image, debug):
    api = Perception(session)
    session.progress(f"Finding the {cmd.target}" if cmd.target else "Reading the Minecraft view", "Vision")
    description, target, frame = api.locate(image, cmd.target)
    if cmd.action == "describe":
        session.report(description)
        return
    x, y = map(round, target.aim)
    print(f"Located {cmd.target} at ({x}, {y}) in {frame.width}x{frame.height}", flush=True)
    if debug or cmd.action == "find":
        preview(frame, target, cmd.target)
    if cmd.action == "find":
        session.report(f"{cmd.target.capitalize()} at ({x}, {y})   ·   .local/preview.png")
        return
    if (cmd.target == "house" and cmd.action in {"approach", "face"}
            and session.bridge and session.bridge.supports_routes is True):
        from .travel import landmark
        session.game_cues = True
        if landmark(session, cmd, frame, target.box):
            return
        session.game_cues = False
        if session.step_label:
            from .desktop import Fault
            raise Fault("Aim at a house with one visible wooden entrance")
    if cmd.action == "follow" and cmd.target == "path":
        from .path import follow
        follow(session, api, frame, target, debug)
        return
    from .navigation import navigate
    navigate(session, api, frame, target, cmd, debug)
