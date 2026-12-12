"""Local proposals and tracking for exposed oak trunks on flat vanilla grass."""
import math

from .desktop import Fault
from .luna import Target
from .tracking import cv2 as cv, track


def trunks(frame):
    """Propose bark bounded above by foliage and below by visible ground.

    These are only proposals. A color match alone cannot authorize movement.
    """
    if cv is None:
        return []
    import numpy as np
    from PIL import Image
    height = min(600, frame.height)
    width = round(frame.width * height / frame.height)
    if not 150 <= width <= 1900:
        return []
    small = frame.resize((width,height), Image.Resampling.BILINEAR)
    r,g,b = cv.split(np.asarray(small).astype(np.int16))
    brown = (r>g+2) & (r>b+5) & (g>b+2) & (r<105) & (10*g > 6*r)
    leaves = (100*g>113*r) & (10*g>12*b) & (r<85) & (g<128)
    grass = (100*g>107*r) & (10*g>14*b)
    mask = cv.morphologyEx(brown.astype(np.uint8),cv.MORPH_OPEN,np.ones((3,3),np.uint8))
    # Bridge narrow cuts from the game's center reticle, never large gaps.
    mask = cv.morphologyEx(mask,cv.MORPH_CLOSE,np.ones((5,5),np.uint8))
    _,_,regions,_ = cv.connectedComponentsWithStats(mask)
    result = []
    sx,sy = frame.width / width, frame.height / height
    for x,y,w,h,area in regions[1:].tolist():
        if not (11 <= w <= .38*height and max(8,.34*w) <= h <= 4.5*w
                and 2 <= x and x+w < width-2 and .15*height < y+h < .85*height
                and area >= .5*w*h):
            continue
        # Exclude overhanging limbs, patches of path and stray brown pixels.
        rows = mask[y:y+h, x:x+w].mean(axis=1)
        good = np.flatnonzero(rows >= .65)
        if len(good) < max(7, .47*h):
            continue
        top, base = int(good[0])+y, int(good[-1])+1+y
        columns = np.flatnonzero(mask[top:base,x:x+w].mean(axis=0) >= .58)
        if len(columns) < max(9,.60*w):
            continue
        left, right = x+int(columns[0]), x+int(columns[-1])+1
        span = right-left
        if not .35*span <= base-top <= 4.3*span or top < 6:
            continue
        lo,hi = max(0,left-round(.72*span)),min(width,right+round(.72*span))
        canopy = leaves[max(0,top-round(1.35*span)):top,lo:hi]
        ground = grass[base:base+max(4,round(.4*span)),lo:hi]
        if canopy.mean() < .53 or ground.mean() < .53:
            continue
        if mask[top:base,left:right].mean() < .73:
            continue
        cx = (left+right)/2
        # Stay on the visible log even for trees with a one-block opening.
        cy = base-min(1.25*span,(base-top)*.47)
        target = Target((left*sx,top*sy,right*sx,base*sy),
                        (cx*sx,cy*sy), (cx*sx,base*sy))
        if target.width >= 9 and target.height >= 12:
            result.append(target.checked(frame.size))
    return result


def selection(frame, candidates):
    """A single candidate or a clear foreground choice by the crosshair."""
    if len(candidates) == 1:
        return candidates[0]
    if len(candidates) > 1:
        center = (frame.width/2, frame.height/2)
        scores = sorted(candidates, key=lambda t: math.dist(center,t.aim))
        near, next_best = (math.dist(center, t.aim) for t in scores[:2])
        if near < .18*frame.height and next_best > max(near*2.5, .38*frame.height):
            return scores[0]
    return None


def refine(frame, estimate, candidates=None):
    """Correct the foliage/bark boundary without switching to another tree."""
    candidates = trunks(frame) if candidates is None else candidates
    x,y = estimate.foot
    matches = [t for t in candidates
               if abs(t.foot[0]-x) <= .48*estimate.width
               and abs(t.foot[1]-y) <= max(.4*estimate.width,.22*estimate.height)
               and .53 <= t.width/estimate.width <= 1.48]
    return matches[0] if len(matches)==1 else estimate


def track_tree(old, new, target, expected, walking):
    """Track bark, re-fitting its exposed edges as the canopy changes."""
    if old.size != new.size:
        raise Fault("Window size changed")
    if cv is None:
        return track(old, new, target, expected, walking)
    candidates = trunks(new)
    try:
        moved, scale = track(old, new, target, expected, walking)
    except Fault:
        # The stationary crosshair can cover most of a faraway log. During
        # rotation only, track the surrounding canopy and path instead. Require
        # a new independent trunk detection right at the predicted location.
        if walking or target.width > .13*old.height:
            raise
        from dataclasses import replace
        x,y = target.aim
        r = max(65, min(160, target.width*1.5))
        area = (max(0,x-r), max(0,y-r), min(x+r,old.width), min(y+r,old.height))
        context, scale = track(old, new, replace(target, box=area), expected)
        delta = tuple(a-b for a,b in zip(context.aim, target.aim))
        if math.dist(delta,expected) > max(12, .55*math.hypot(*expected)):
            raise Fault("Tree movement did not match the camera")
        moved = target.transform(*delta, scale).checked(new.size)
        fitted = refine(new, moved, candidates)
        if fitted is moved:
            raise Fault("Lost the exposed tree trunk")
        return fitted, scale
    fitted = refine(new, moved, candidates)
    if fitted is not moved and (.83 <= fitted.width/moved.width <= 1.18
                                and math.dist(fitted.foot,moved.foot) <= max(6, .16*moved.width)):
        return fitted, scale
    return moved, scale
