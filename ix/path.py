"""Short, visible village dirt paths on flat ground. Stop at uncertain geometry."""
from contextlib import closing
import math
from statistics import median
import time

from .desktop import Fault
from .luna import Target, unchanged
from .pointer import pointer, move, degrees_per_count
from .screen import world
from .signals import check_step

try:
    import cv2 as cv
    import numpy as np
except ImportError:
    cv = None

HEIGHT = 300
BANDS = range(159, 225, 6)


class PathBoundary(Fault):
    """Visible split or widening. Never choose a new branch for the player."""


def surface(frame):
    if cv is None:
        raise Fault("Following a village path requires ./inputx --setup-cv")
    width = round(HEIGHT * frame.width/frame.height)
    if not 165 <= width <= 900:
        raise Fault("Keep a normal first-person view of the path")
    return np.asarray(frame.resize((width, HEIGHT)))


def detect(frame):
    """Follow one connected ribbon through the lower view, ignoring the HUD."""
    small = surface(frame)
    h, w = small.shape[:2]
    r,g,b = cv.split(small.astype(np.float32))
    # Vanilla tan dirt path, including shadow. Require both hue and shape.
    # The cool light at dusk reduces green/blue contrast. Keep the red
    # criterion and a brightness floor, so grass and night remain excluded.
    ratio = np.clip(1.13+(r-90)/120,1.13,1.48)
    mask = ((r>52)&(r>1.09*g)&(r<1.34*g)&(g>ratio*b)&(g<2.45*b)).astype(np.uint8)
    ahead = np.s_[175:221,w//2-17:w//2+17]
    colors = r[ahead][mask[ahead]!=0]
    if len(colors)<560:
        raise Fault("No dirt path under the center of the view")
    # A dark vertical log wall can have almost the same hue as the ground.
    mask[r < .70*np.median(colors)] = 0
    mask = cv.morphologyEx(mask, cv.MORPH_CLOSE, np.ones((3,6), np.uint8))
    spans = []
    for y in reversed(BANDS):
        candidates = []
        for l, r in np.flatnonzero(np.diff(np.pad(mask[y],1))).reshape(-1,2):
            if r-l < 22:
                continue
            if not spans:
                connected = l+4 < w/2 < r-4
            else:
                a,b,_ = spans[-1]
                connected = min(b,r)-max(a,l) >= .52*min(b-a,r-l)
            if connected:
                candidates.append((int(l), int(r)))
        if len(candidates) > 1:
            raise PathBoundary("Path interrupted. Choose the next direction manually.")
        if not candidates:
            raise Fault("Path lost or obstructed. Stand on the path and look slightly down.")
        l,r = candidates[0]
        if r-l > .78*h or (y < 174 and (r-l > .55*h or l==0 or r==w)):
            raise PathBoundary("Path widens or branches. Choose the next direction manually.")
        spans.append((l, r, y))
    spans.reverse()
    centers = [(l+r)/2 for l,r,_ in spans]
    far = median(centers[:5])
    near = median(centers[5:])
    widths = [r-l for l,r,_ in spans]
    if median(widths[:5]) > median(widths[-5:])*1.14:
        raise PathBoundary("Possible junction ahead")
    # Minecraft paths have ragged block edges. Intersect their interiors
    # to find a continuous, straight strip through the entire sampled area.
    left = max(l for l,_,_ in spans) + 5
    right = min(r for _,r,_ in spans) - 5
    if right-left < 10:
        raise Fault("No continuous strip of clear path")
    far = min(right,max(left,far))
    near = min(right,max(left,near))
    if left+4 <= w/2 <= right-4:
        # There is uninterrupted path directly ahead. Alternating grass
        # blocks on the outer edges should not induce left/right oscillation.
        far = w/2
    elif abs(near-far) > 36 or abs(far-w/2) > .16*h:
        raise Fault("Angle to the path is too steep")
    sx,sy = frame.width/w, frame.height/h
    target = Target((min(l for l,_,_ in spans)*sx,BANDS[0]*sy,
                     max(r for _,r,_ in spans)*sx,BANDS[-1]*sy),
                    (far*sx, BANDS[2]*sy), (near*sx,BANDS[-1]*sy)).checked(frame.size)
    return target, mask


def progress(before, after):
    """Validate perspective expansion and downward flow on the path itself."""
    if before.size != after.size:
        raise Fault("Game window changed during movement")
    _, mask = detect(before)
    a, b = [cv.cvtColor(surface(frame), cv.COLOR_RGB2GRAY) for frame in (before,after)]
    h,w = a.shape
    roi = np.zeros_like(mask)
    roi[140:194,w//2-50:w//2+50] = 255
    roi[142:161,w//2-11:w//2+11] = 0
    points = cv.goodFeaturesToTrack(a, 165, .006, 3, mask=roi*mask)
    if points is None or len(points) < 14:
        raise Fault("Too little path texture to verify movement")
    # At 300 px high, a larger LK window spans several independently
    # expanding texels and can misread perspective change as a stall.
    opts = dict(winSize=(11,11), maxLevel=3)
    new, valid, err = cv.calcOpticalFlowPyrLK(a,b,points,None,**opts)
    old, back, _ = cv.calcOpticalFlowPyrLK(b,a,new,None,**opts)
    stable = ((valid & back).ravel().astype(bool) & (err.ravel()<12)
              & (np.linalg.norm((points-old).reshape(-1,2),axis=1)<1.7))
    if stable.sum() < 12:
        raise Fault("No reliable ground motion")
    src, dst = points[stable].reshape(-1,2), new[stable].reshape(-1,2)
    transform, inliers = cv.estimateAffine2D(src,dst,ransacReprojThreshold=1.6)
    if transform is None or inliers.sum() < 10 or inliers.mean() < .3:
        raise Fault("Ground motion was inconsistent")
    flow = np.median((dst-src)[inliers.ravel()!=0],axis=0)
    kx,ky = transform[0,0], transform[1,1]
    if (not 1.015 < kx < 1.40 or not 1.02 < ky < 1.85 or not 1.5 < flow[1] < 46
            or abs(flow[0]) > 16 or abs(transform[1,0]) > .13):
        raise Fault("Forward progress stalled or changed direction")
    print(f"Ground motion {flow[1]:.1f} px • scale {kx:.2f} × {ky:.2f}", flush=True)
    return float(flow[1])


def follow(session, api, first, original, debug):
    target, _ = detect(first)
    if (abs(original.aim[0]-target.aim[0]) > .12*first.height
            or not original.box[0] <= target.aim[0] <= original.box[2]
            or not original.box[1] <= target.aim[1] <= original.box[3]):
        raise Fault("Could not match the selected path to the ground")
    frame = first
    deadline = time.monotonic()+45
    focal = first.height/(2*math.tan(math.radians(session.profile.fov/2)))
    gain = focal * math.radians(degrees_per_count(session.profile))
    with closing(pointer(session)) as device:
        for step in range(20):
            for correction in range(4):
                if time.monotonic() >= deadline:
                    raise Fault("Reached the path observation deadline")
                target, _ = detect(frame)
                error = target.aim[0]-frame.width/2
                print(f"Path {step} • center error {error:+.0f} px",flush=True)
                if abs(error) <= frame.height*.038:
                    break
                if correction == 3:
                    raise Fault("Cannot center the path")
                if not unchanged(frame,world(session)):
                    raise Fault("Path view changed unexpectedly")
                count = round(max(-.07*frame.height,min(.07*frame.height,.74*error))/gain)
                session.progress("Centering on the path", "Aiming")
                move(session, device, count, 0)
                frame = world(session)
                new, _ = detect(frame)
                if abs(new.aim[0]-frame.width/2) >= abs(error)-2:
                    raise Fault("Path alignment stalled")
            if debug:
                from .vision import preview
                preview(frame,target,"path")
            if step % 5 == 0:
                session.progress("Checking the path ahead", "Verifying")
                ok,frame = api.verify(first,original,frame,target,"path","continue" if step else "depart")
                if not ok:
                    raise Fault("No clear path ahead")
            current = world(session)
            if not unchanged(frame,current) or not unchanged(frame,current,target.box):
                raise Fault("Path changed before stepping")
            # Vary the step with available space and heading uncertainty.
            clearance = min(target.aim[0]-target.box[0],target.box[2]-target.aim[0])
            hold = max(.10,min(.18,(clearance-abs(error))/frame.height))
            if session.evidence:
                current.save(session.evidence/f"path-{step:02}-before.png",compress_level=1)
            check_step(session)
            session.progress(f"Following the path   ·   Step {step+1}", "Walking")
            session.press(session.profile.keys["forward"], hold, travel=True)
            session.wait(.19)
            frame = world(session)
            for _ in range(5):
                session.wait(.08)
                latest = world(session)
                if unchanged(frame,latest,target.box):
                    frame = latest
                    break
                frame = latest
            else:
                raise Fault("Path view did not settle")
            if session.evidence:
                frame.save(session.evidence/f"path-{step:02}.png",compress_level=1)
            progress(current, frame)
            try:
                detect(frame)
            except PathBoundary as boundary:
                unit = "step" if step == 0 else "steps"
                session.report(f"Stopped after {step+1} {unit}. {boundary}")
                return
    session.report("Stopped after following the visible path")
