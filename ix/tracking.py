"""Local tracking between observations. Refuse weak or inconsistent matches."""
import math
from PIL import Image, ImageChops, ImageDraw, ImageStat
from .desktop import Fault

try:
    import cv2
    import numpy as np
except ImportError:
    cv2 = None


def centered_water(frame, target):
    """Check all four gaps around the Minecraft crosshair at native resolution."""
    cx,cy = frame.width//2, frame.height//2
    l,t,r,b = target.box
    unit = max(2, min(frame.width//270,frame.height//180))
    if not (l+unit <= cx <= r-unit and t+unit <= cy <= b-unit):
        raise Fault("Crosshair outside the water")
    pixels = frame.load()
    for sx,sy in ((-1,1),(1,1),(-1,-1),(1,-1)):
        samples = [pixels[cx+sx*x,cy+sy*y] for x in range(unit,unit*2+1)
                   for y in range(unit,unit*2+1)]
        blue = sum(b > 1.23*g and b > 1.55*r and b-r > 35 and b > 65 for r,g,b in samples)
        if blue < .78*len(samples):
            raise Fault("Crosshair not surrounded by clear water")


def water_aim(frame, target):
    """Find a connected blue surface overlapping the selection, excluding posts."""
    if cv2 is None:
        return target
    from .luna import Target
    # Extend the search to the edges of small, partially boxed fountains.
    l,t,r,b = map(round,target.box)
    pad = min(80, round(max(target.width, target.height)*1.5))
    x0,y0 = max(0,l-pad), max(0,t-pad)
    x1,y1 = min(frame.width,r+pad), min(frame.height,b+pad)
    red,green,blue = cv2.split(np.asarray(frame.crop((x0,y0,x1,y1))).astype(np.float32))
    mask = ((blue > 1.23*green) & (blue > 1.55*red) &
            (blue-red > 35) & (blue > 65)).astype(np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5,5),np.uint8))
    _, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
    overlap = np.bincount(labels[t-y0:b-y0,l-x0:r-x0].ravel(),minlength=len(stats))
    overlap[0] = 0
    idx = int(overlap.argmax())
    if overlap[idx] < max(60, .09 * (r-l)*(b-t)) or np.count_nonzero(overlap > .5*overlap[idx]) > 1:
        raise Fault("No single clear water surface in the selected area")
    xx,yy,w,h,_ = map(int,stats[idx])
    left, top = x0+xx,y0+yy
    component = (labels[yy:yy+h,xx:xx+w] == idx).astype(np.uint8)
    dist = cv2.distanceTransform(np.pad(component,1),cv2.DIST_L2,5)[1:-1,1:-1]
    y,x = np.unravel_index(np.argmax(dist),dist.shape)
    if dist[y,x] < 5:
        raise Fault("Selected water is too narrow to aim at")
    ax,ay = round(target.aim[0])-left,round(target.aim[1])-top
    if 0<=ax<w and 0<=ay<h and dist[ay,ax] >= min(28,.78*dist[y,x]):
        x,y = ax,ay
    box = (left,top,left+w,top+h)
    return Target(box,(left+int(x),top+int(y)),(left+w/2,top+h)).checked(frame.size)


def track_water(old, new, target, expected):
    """Use the banks for optical flow when the animated water lacks corners."""
    if cv2 is None or min(target.width,target.height) > 130:
        return track(old,new,target,expected)
    from dataclasses import replace
    l,t,r,b = target.box
    # No walking here. During camera rotation, the rim and water move together.
    context = replace(target,box=(max(0,l-56),max(0,t-56),min(r+56,old.width),min(b+56,old.height)))
    moved, scale = track(old,new,context,expected)
    dx,dy = (a-b for a,b in zip(moved.aim,target.aim))
    if dx*expected[0]+dy*expected[1] <= 0:
        raise Fault("Uncertain water motion")
    actual = target.transform(dx,dy,scale).checked(new.size)
    # The crosshair can invert a few pixels. Still require the same blue
    # surface to cover the predicted area before allowing another pulse.
    surface = water_aim(new,actual)
    if (not .65 <= surface.width/actual.width <= 1.45 or not .65 <= surface.height/actual.height <= 1.45
            or math.dist(surface.box,actual.box) > max(9,.26*max(actual.width,actual.height))):
        raise Fault("Water surface lost")
    return actual,scale


def _region(target):
    """Track the interior independently of where the camera aims on the object."""
    l, t, r, b = target.box
    x,y = (l+r)/2, (t+b)/2
    a = min(.38 * target.width, 109)
    c = min(.36 * target.height, 135)
    if min(a, c) < 3:
        raise Fault("Target has no stable interior")
    return x-a, y-c, x+a, y+c


def _flow(old, new, target, seed=None):
    """Forward/backward Lucas-Kanade check and robust similarity fit."""
    gray = [np.asarray(f.convert("L")) for f in (old, new)]
    mask = np.zeros_like(gray[0])
    x1, y1, x2, y2 = map(round, _region(target))
    mask[y1:y2, x1:x2] = 255
    h, w = mask.shape
    # Scale the exclusion with Minecraft GUI pixels. A fixed exclusion leaves
    # the ends of a large, stationary crosshair as the strongest "corners".
    unit = max(1, min(w//270,h//180))
    span, thick = unit*6+3, unit+3
    mask[h//2-span:h//2+span, w//2-thick:w//2+thick] = 0
    mask[h//2-thick:h//2+thick, w//2-span:w//2+span] = 0
    points = cv2.goodFeaturesToTrack(gray[0], 120, .006, 4, mask=mask)
    if points is None or len(points) < 8:
        raise Fault("Too few features on target")
    options = dict(winSize=(25, 25), maxLevel=4)
    initial, reverse = None, None
    if seed:
        dx,dy,k = seed
        origin = np.array(target.aim, dtype=np.float32)
        initial = (points-origin)*k + origin + np.array([dx,dy], dtype=np.float32)
        reverse = points.copy()
        options.update(flags=cv2.OPTFLOW_USE_INITIAL_FLOW, maxLevel=2)
    nxt, ok1, err = cv2.calcOpticalFlowPyrLK(*gray, points, initial, **options)
    back, ok2, _ = cv2.calcOpticalFlowPyrLK(gray[1], gray[0], nxt, reverse, **options)
    delta = np.linalg.norm((points - back).reshape(-1, 2), axis=1)
    keep = (ok1 & ok2).ravel().astype(bool) & (delta < 1.7) & (err.ravel() < 24)
    if keep.sum() < (max(12, len(points)*.15) if seed else max(7, len(points)*.3)):
        raise Fault("Target lost during tracking")
    mat, inliers = cv2.estimateAffinePartial2D(points[keep], nxt[keep], ransacReprojThreshold=3.5)
    # A corner-on log shows two planes. A majority fit is only sufficient
    # when a separate patch search also supports that displacement and scale.
    enough = inliers is not None and (inliers.mean() >= .65 or
             (seed is not None and inliers.sum() >= 20 and inliers.mean() > .5))
    if mat is None or not enough or abs(mat[1,0]) > .2:
        raise Fault("Inconsistent feature motion")
    x, y = target.aim
    moved = mat @ np.array([x,y,1])
    return float(moved[0]-x), float(moved[1]-y), math.hypot(mat[0,0], mat[1,0])


def _patch(old, new, target, expected, walking):
    """Coarse-to-fine translation and scale search for hosts without OpenCV."""
    w, h = old.size
    ratio = min(1, 480/w)
    dims = round(w*ratio), round(h*ratio)
    small = [im.resize(dims, Image.Resampling.BILINEAR) for im in (old, new)]
    l,t,r,b = _region(target)
    x,y = target.aim
    scale_x, scale_y = dims[0]/w, dims[1]/h
    shape = (min(18,max(6,int((r-l)*scale_x))),min(24,max(8,int((b-t)*scale_y))))
    # Minecraft draws the crosshair over the object being tracked. On a
    # distant trunk these few bright pixels can dominate the matching error.
    clear = Image.new("L", dims, 255)
    draw = ImageDraw.Draw(clear)
    cx,cy = dims[0]/2, dims[1]/2
    unit = max(1, min(w//270,h//180))*ratio
    thick, span = max(1.4,unit), max(3,6*unit)
    draw.rectangle((cx-thick,cy-span,cx+thick,cy+span), fill=0)
    draw.rectangle((cx-span,cy-thick,cx+span,cy+thick), fill=0)
    threshold = [0] * 236 + [255] * 20
    def sample(im, dx, dy, k):
        box = ((x+dx+(l-x)*k)*scale_x, (y+dy+(t-y)*k)*scale_y,
               (x+dx+(r-x)*k)*scale_x, (y+dy+(b-y)*k)*scale_y)
        if box[0] < 0 or box[1] < 0 or box[2] > im.width or box[3] > im.height:
            return None
        patch = im.resize(shape, Image.Resampling.BILINEAR, box=box)
        mask = None
        if box[0] < cx+span+1 and box[2] > cx-span-1 and box[1] < cy+span+1 and box[3] > cy-span-1:
            mask = clear.resize(shape, Image.Resampling.BILINEAR, box=box).point(threshold)
        return patch,mask
    start = sample(small[0], 0, 0, 1)
    if start is None:
        raise Fault("Target cropped")
    reference, original_mask = start
    if original_mask and sum(original_mask.tobytes()) < shape[0]*shape[1]*255*.35:
        raise Fault("Crosshair obscures the target")
    contrast = sum(ImageStat.Stat(reference,original_mask).stddev)/3
    if contrast < 3:
        raise Fault("Insufficient texture for tracking")
    def score(dx,dy,k):
        candidate = sample(small[1],dx,dy,k)
        if candidate is None:
            return math.inf
        patch, mask = candidate
        diff = ImageChops.difference(reference, patch).convert("L")
        if original_mask:
            mask = ImageChops.darker(mask, original_mask) if mask else original_mask
        n = shape[0]*shape[1]
        if mask:
            count = sum(mask.tobytes()) // 255
            if count < .35*n:
                return math.inf
            return sum(ImageChops.multiply(diff,mask).tobytes()) / count
        return sum(diff.tobytes()) / n
    def grid(cx,cy,rx,ry,step,scales):
        return sorted((score(i,j,k),i,j,k)
                      for i in range(round(cx)-rx,round(cx)+rx+1,step)
                      for j in range(round(cy)-ry,round(cy)+ry+1,step)
                      for k in scales)
    step = max(3, min(10,round(min(r-l,b-t)/10)))
    sx,sy = expected
    rx = step * math.ceil((.035*w + abs(sx)*.38)/step)
    ry = step * math.ceil((.035*h + abs(sy)*.38)/step)
    scales = (.96,1.03,1.12,1.22,1.34,1.46) if walking else (.93,1,1.07)
    options = grid(sx,sy,rx,ry,step,scales)
    _, dx,dy,k = options[0]
    fine = grid(dx,dy,step,step,2,[k+i*.0225 for i in (-2,-1,0,1,2)])
    best,dx,dy,k = fine[0]
    if best > min(18, max(4, contrast*.82)):
        raise Fault("Target appearance changed")
    for error,u,v,_ in options[:30]:
        if error > best * 1.12 + .12:
            break
        if math.hypot(u-dx,v-dy) > max(14,min(b-t,r-l)*.35):
            raise Fault("Ambiguous target motion")
    return dx,dy,k


def track(old, new, target, expected=(0,0), walking=False):
    if old.size != new.size:
        raise Fault("Window size changed")
    if cv2 is not None:
        try:
            try:
                dx,dy,scale = _flow(old, new, target)
            except Fault:
                # A large crosshair or nearby texture can move farther than LK
                # can search. Seed a second bidirectional fit with a patch,
                # require agreement, and give up if either check is weak.
                seed = _patch(old,new,target,expected,walking)
                if not walking and (math.dist(seed[:2],expected) > max(12,.45*math.hypot(*expected))
                                    or abs(seed[2]-1) > .1):
                    raise Fault("Unexpected camera displacement")
                dx,dy,scale = _flow(old,new,target,seed)
                if math.hypot(dx-seed[0],dy-seed[1]) > 9 or abs(scale-seed[2]) > .08:
                    raise Fault("Inconsistent target motion")
        except cv2.error as e:
            raise Fault("OpenCV could not track the target") from e
    else:
        dx,dy,scale = _patch(old, new, target, expected, walking)
    w,h = new.size
    if not (.82 <= scale <= (1.55 if walking else 1.2)) or abs(dx) > .19*w or abs(dy) > .21*h:
        raise Fault("Unreliable target scale or displacement")
    moved = target.transform(dx,dy,scale)
    # The canopy may run out of frame. Keep the tracked point and base visible.
    l,t,r,b = moved.box
    from dataclasses import replace
    moved = replace(moved, box=(max(0,l), max(0,t), min(w,r), min(h,b)))
    return moved.checked(new.size), scale


def panel_changed(before, after, target):
    """Check that the panel has moved independently of its surroundings."""
    if before.size != after.size:
        return False
    l,t,r,b = target.box
    w,h = target.width,target.height
    middle = (l+.29*w, t+.42*h, r-.29*w, b-.075*h)
    sides = [(l-.7*w,t+.18*h,l-.22*w,b-.12*h), (r+.22*w,t+.18*h,r+.7*w,b-.12*h)]
    if sides[0][0] < 0 or sides[1][2] > before.width:
        return False
    def fraction(box):
        diff = ImageChops.difference(before.crop(box), after.crop(box))
        red,green,blue = diff.split()
        peak = ImageChops.lighter(red,ImageChops.lighter(green,blue))
        return sum(peak.histogram()[25:]) / (peak.width * peak.height)
    return fraction(middle) >= .55 and all(fraction(side) <= .12 for side in sides)
