"""Match ray-tested Minecraft landmarks against the crosshair or a facade."""
import math

from .tree_goal import _camera


_DOORS = {name + "_door" for name in (
    "oak", "spruce", "birch", "jungle", "acacia", "dark_oak", "pale_oak",
    "crimson", "warped", "mangrove", "bamboo", "cherry", "poplar",
)}


def _panel(item):
    """Use the slab itself, which can be offset from the block center."""
    return item.get("aimX", item["x"]+.5), item["aim"], item.get("aimZ", item["z"]+.5)


def _hits(hit, item):
    return (hit and hit["id"] == item["id"] and hit["x"] == item["x"] and hit["z"] == item["z"]
            and (hit["y"] == item["y"] or item["kind"] == "door" and hit["y"] == item["y"]+1))


def _entrance(item, pixel, box):
    """Reject panels at another depth or straddling the edge of the house."""
    left, top, right, bottom = box
    w, h = right-left, bottom-top
    x, _, z = _panel(item)
    head = pixel((x, item["y"]+1.95, z))
    foot = pixel((x, item["y"]+.05, z))
    if head is None or foot is None:
        return False
    height = foot[1] - head[1]
    if not .18*h <= height <= 1.05*h or height > 1.2*w:
        return False
    if head[1] < top-.08*h or not bottom-.42*h <= foot[1] <= bottom+.20*h:
        return False
    return all(left+.04*w < u < right-.04*w for u,_ in (head, foot))


def choose(view, subject, image_size, fov, box=None):
    """Select a single visible landmark. A house needs a matching Luna facade."""
    if subject not in {"house", "door", "chest"} or (subject == "house" and box is None):
        return None
    width, height = image_size
    if not (width > 0 and height > 0 and 0 < fov < 180):
        return None
    if box is not None:
        left, top, right, bottom = box
        if not (0 <= left < right <= width and 0 <= top < bottom <= height):
            return None
    focal = height/(2*math.tan(math.radians(fov*.5)))

    def pixel(point):
        side, up, depth = _camera(view, point)
        if depth <= 0:
            return None
        return width/2 + side*focal/depth, height/2 - up*focal/depth

    kind = "door" if subject == "house" else subject
    distance = view.get("renderDistance", 32)
    if type(distance) is not int or not 1 <= distance <= 512:
        return None
    accepted = _DOORS if kind == "door" else {"chest"}
    choices = []
    for item in view.get("landmarks", ()):
        if item["kind"] != kind or item["id"] not in accepted:
            continue
        point = _panel(item)
        if math.dist(point,(view["x"], view["eye"], view["z"])) > distance:
            continue
        pos = pixel(point)
        if pos is None:
            continue
        x,y = pos
        if not (0 <= x < width and 0 <= y < height):
            continue
        if box is not None and not (left <= x <= right and top <= y <= bottom):
            continue
        if subject == "house":
            if not _entrance(item, pixel, box):
                continue
        elif _hits(view.get("hit"), item):
            return item
        choices.append((math.hypot(x-width/2,y-height/2), item))
    if not choices:
        return None
    if len(choices) == 1:
        return choices[0][1]
    if subject == "house":
        return None
    choices.sort(key=lambda pair: pair[0])
    error = choices[0][0]
    if choices[1][0]-error < max(focal*math.tan(math.radians(1.5)), .2*error):
        return None
    return choices[0][1]
