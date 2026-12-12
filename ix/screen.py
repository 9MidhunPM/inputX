"""Window-only captures and conservative vanilla Minecraft menu detection."""
from io import BytesIO
from PIL import Image
import time

from .desktop import Fault, run


def capture(session, phase="running"):
    target = session.check(phase=phase).window
    image = read_window(target)
    session.check(phase=phase)
    return image


def read_window(target):
    raw = run(["grim", "-T", target, "-t", "ppm", "-"], timeout=1.1, binary=True)
    with Image.open(BytesIO(raw)) as image:
        if image.width < 320 or image.height < 200:
            raise Fault("Minecraft window too small")
        return image.convert("RGB")


def _buttons(frame, scale):
    # Detect outlined vanilla 200x20 buttons at the horizontal center, without
    # trusting colors in the scene or any text in an image.
    w, h = frame.size
    col = frame.load()
    center = w // 2
    width = 200 * scale
    if w < width + 4:
        return []
    left = center - width // 2
    samples = range(left + 5 * scale, left + width - 4 * scale, 4 * scale)
    lines = []
    for y in range(0, h - 19 * scale):
        # The gap between two half-buttons exposes the world. Sample
        # the outer button edges, not the brightness of that gap.
        if col[left + 4 * scale, y] > 30 or col[left + width - 4 * scale, y] > 30:
            continue
        if col[left + 4 * scale, y + 2 * scale] < 50:
            continue
        if sum(col[x, y] < 32 and col[x, y + 19 * scale] < 32 and
               col[x, y + 3 * scale] > 45 for x in samples) >= len(samples) * .87:
            if not lines or y - lines[-1] > scale:
                lines.append(y)
    return lines


def _hotbar(frame, scale):
    # The nine vanilla item slots repeat every 20 GUI pixels along the bottom.
    w, h = frame.size
    if 184 * scale > w or 25 * scale > h:
        return False
    pix = frame.load()
    for shift in range(-scale, scale + 1):
        x0 = w // 2 - 90 * scale + shift
        for y in range(h - 22 * scale - scale, h - 22 * scale + scale + 1):
            edges = 0
            for i in range(9):
                x = x0 + i * 20 * scale
                xmid = x + 10 * scale
                top = [pix[xmid, y + offset * scale] for offset in (0, 1, 2)]
                if max(top) - min(top) < 24:
                    continue
                grid = [pix[x + offset * scale, y + 6 * scale] for offset in (-1, 0, 1, 2)]
                if max(grid) - min(grid) >= 23:
                    edges += 1
            if edges >= 6:
                return True
    return False


def screen_kind(frame):
    w, h = frame.size
    frame = frame.convert("L")
    scales = range(1, min(w // 270, h // 180, 12) + 1)
    for scale in scales:
        lines = _buttons(frame, scale)
        # Vanilla 26.4 has four outlined rows in fixed locations. Hovering
        # highlights one row. Do not hit Escape in arbitrary option dialogs.
        start = h / 4 + 8 * scale
        expected = (start + offset * scale for offset in (0, 24, 72, 96))
        if sum(any(abs(line - pos) <= 2*scale for line in lines) for pos in expected) >= 3:
            return "pause"
    return "world" if any(_hotbar(frame, s) for s in scales) else "unknown"


def world(session, phase="running"):
    image = capture(session, phase)
    if screen_kind(image) != "world":
        raise Fault("Return to first-person gameplay with the HUD visible, then try again")
    return image


def resume(session, phase="running"):
    # The first explicit command can resume a paused game. On submission, only
    # undo a focus-loss pause following our own verified rofi session.
    for _ in range(5):
        image = capture(session, phase)
        kind = screen_kind(image)
        if kind == "world":
            return image
        if kind == "pause" and (phase == "arming" or session.profile.pause):
            session.wait(.06, phase)
            if screen_kind(capture(session, phase)) == "pause":
                print("Resuming verified pause menu", phase, flush=True)
                session.check("resume", phase=phase)
                for _ in range(7):
                    session.wait(.07, phase)
                    image = capture(session, phase)
                    if screen_kind(image) == "world":
                        return image
                break
        session.wait(.07, phase)
    if session.evidence:
        image.save(session.evidence / f"resume-{phase}-failed.png", compress_level=1)
        print("Last menu classification", screen_kind(image), flush=True)
    raise Fault("Could not verify gameplay. Return to the world with the HUD visible and try again.")
