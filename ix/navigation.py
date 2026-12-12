"""Bounded feedback control. A new observation is required after every action."""
from contextlib import closing
import math
import time

from .desktop import Fault
from .luna import LANDMARKS, unchanged, validate_appearance
from .profile import KEY, Profile
from .pointer import degrees_per_count, move, pointer
from .screen import world
from .signals import check_step
from .tracking import panel_changed, track, track_water


class Controller:
    def __init__(self, session, device, frame, target, subject, debug):
        self.session, self.device = session, device
        self.frame, self.target, self.subject, self.debug = frame, target, subject, debug
        self.focal = frame.height / (2 * math.tan(math.radians(session.profile.fov / 2)))
        self.nominal = self.focal * math.radians(degrees_per_count(session.profile))
        self.gain = [self.nominal, self.nominal]
        self.turns = 0
        self.observations = 0
        self.deadline = time.monotonic() + 55

    def error(self):
        return tuple(v - length/2 for v, length in zip(self.target.aim, self.frame.size))

    def preview(self, save=True):
        x,y = self.error()
        print(f"{self.subject} • crosshair error {x:+.0f}, {y:+.0f} px • width {self.target.width:.1f} px", flush=True)
        if save and self.debug:
            from .vision import preview
            preview(self.frame, self.target, self.subject)

    def confirm(self):
        if time.monotonic() > self.deadline:
            raise Fault("Observation deadline reached")
        fresh = world(self.session)
        if not unchanged(self.frame, fresh) or not unchanged(self.frame, fresh, self.target.box):
            raise Fault("Scene changed outside the controller")
        self.frame = fresh

    def observe(self, expected=(0,0), walking=False):
        frame = world(self.session)
        if not walking and any(expected):
            # A compositor capture may precede Minecraft's next rendered
            # frame, particularly while recording. Never repeat mouse input
            # while waiting for evidence of the first pulse.
            for _ in range(3):
                if not unchanged(self.frame, frame, self.target.box):
                    break
                self.session.wait(.045)
                frame = world(self.session)
        if walking:
            # Wait out walk bob and momentum before measuring scale. A camera
            # still moving after release is not a safe basis for the next step.
            for _ in range(5):
                self.session.wait(.08)
                settled = world(self.session)
                if unchanged(frame, settled) and unchanged(frame, settled, self.target.box):
                    frame = settled
                    break
                frame = settled
            else:
                raise Fault("Camera did not settle after key release")
        if self.session.evidence:
            self.observations += 1
            tag = "step" if walking else "turn"
            frame.save(self.session.evidence / f"observe-{self.observations:02}-{tag}.png", compress_level=1)
        if self.subject == "water" and not walking:
            target, scale = track_water(self.frame, frame, self.target, expected)
        elif self.subject == "tree":
            from .trees import track_tree
            target, scale = track_tree(self.frame, frame, self.target, expected, walking)
        else:
            target, scale = track(self.frame, frame, self.target, expected, walking)
        validate_appearance(frame,target,self.subject)
        self.frame, self.target = frame, target
        self.preview(save=False)
        return scale

    def align(self, horizontal=False):
        # Estimate the local pixels/count from the observed response to each pulse.
        tolerance = max(6, round(self.frame.height*.016))
        if self.subject == "water":
            tolerance = min(tolerance, max(5, round(.13*min(self.target.height, self.target.width))))
        if self.subject == "tree":
            tolerance = min(tolerance, max(4, round(.22*min(self.target.height,self.target.width))))
        for _ in range(10):
            ex, ey = self.error()
            if horizontal:
                ey = 0
            if max(abs(ex),abs(ey)) <= tolerance:
                return
            self.confirm()
            if self.turns >= 22:
                raise Fault("Camera correction limit reached")
            self.turns += 1
            counts = []
            for error, gain in zip((ex,ey),self.gain):
                desired = min(abs(error)*.78, self.frame.height*.085)
                count = max(1,round(desired/gain))
                counts.append(int(math.copysign(count,error)) if abs(error) > tolerance*.5 else 0)
            expected = tuple(-n*g for n,g in zip(counts,self.gain))
            sx = "right" if ex > 0 else "left"
            sy = "down" if ey > 0 else "up"
            direction = sx if abs(ex) >= abs(ey) else sy
            self.session.progress(f"Looking {direction} toward the {self.subject}", "Aiming")
            move(self.session, self.device, *counts)
            self.observe(expected)
            next_error = self.error()
            for i,(before,after,count) in enumerate(zip((ex,ey), next_error, counts)):
                if not count:
                    continue
                response = (before-after)/count
                if not .15*self.nominal <= response <= 3*self.nominal:
                    raise Fault("No reliable camera response. Check sensitivity and mouse capture.")
                self.gain[i] = .30*self.gain[i] + .70*response
            new = max(abs(next_error[0]),0 if horizontal else abs(next_error[1]))
            if new >= max(abs(ex),abs(ey)) - 1:
                raise Fault("Alignment stalled")
        raise Fault("Unable to center the target")

    def distance(self):
        # Centered, upright Minecraft landmarks on flat terrain. A one-block
        # face spans f / distance pixels. Oblique trunks tend to stop earlier.
        t = self.target
        if self.subject == "tree":
            return self.focal / t.width
        if self.subject == "door":
            return self.focal / max(t.width, t.height / 2)
        if self.subject == "chest":
            return .9 * self.focal / t.width
        if self.subject == "house":
            height = t.foot[1] - t.aim[1]
            if height < 8:
                raise Fault("Cannot see the base of the house")
            return min(1.62 * self.focal / height, 3.4 * self.frame.width / t.width)
        raise Fault("No distance calibration for this target")

    def near_house(self):
        # Keep the whole front visible and allow room for a stoop. Require
        # both perspective cues so a wide, distant facade cannot end a walk.
        return (self.subject == "house" and self.target.width >= self.frame.width/2
                and self.target.height >= self.frame.height/3)

    def approach(self, api, first, original, after=""):
        progress, stalls = 1.0, 0
        threshold = 4.5 if self.subject == "house" else 3.25
        # With less than a block of exposed bark, leaves can extend several
        # blocks beyond the base at head height. Stay outside that canopy.
        low = self.subject == "tree" and original.height < original.width*1.16
        if low:
            threshold = 4.75
        for step in range(21):
            self.align(horizontal=self.subject == "house")
            foot_y = self.target.foot[1] / self.frame.height
            distance = self.distance()
            check_near = distance <= threshold or self.near_house()
            print(f"Estimated {self.subject} distance {distance:.1f} blocks", flush=True)
            if step % 5 == 0 or check_near:
                stage = "depart" if step == 0 else "continue"
                if check_near:
                    stage = "use" if after == "open" else "arrive"
                self.session.progress(f"Checking the {self.subject}" if check_near else
                                      f"Checking the route to the {self.subject}", "Verifying")
                verified, self.frame = api.verify(first, original, self.frame, self.target, self.subject, stage)
                if not verified:
                    raise Fault("Stopped. Visual confirmation failed.")
                if check_near:
                    self.confirm()
                    self.preview()
                    if after == "open":
                        self.open_door(api)
                    elif after == "up":
                        self.session.progress("Looking up at the tree", "Aiming")
                        move(self.session, self.device, 0, -self.session.profile.look/degrees_per_count(self.session.profile))
                        if unchanged(self.frame, world(self.session)):
                            raise Fault("Stopped. Upward look could not be verified.")
                        self.session.report("Stopped near the tree and looked up")
                    elif step and progress > 1.05:
                        self.session.report(f"Stopped near the {self.subject}")
                    else:
                        self.session.report(f"Already near the {self.subject}")
                    return
            if foot_y >= .86:
                raise Fault("Stopped. Target base at edge of view.")
            if step == 20:
                break
            self.confirm()
            # Reduce the change in scale of close objects between frames.
            limit = .32 if self.subject == "tree" and distance > 8 else .22
            hold = max(.09, min(limit, distance*.035, (distance-threshold+.45)/6.0))
            measure = f"Step {step+1}" if self.subject=="house" else f"~{distance:.1f} blocks away"
            check_step(self.session)
            self.session.progress(f"Toward the {self.subject}   ·   {measure}", "Walking")
            self.session.press(self.session.profile.keys["forward"], hold, travel=True)
            self.session.wait(.18)
            scale = self.observe(walking=True)
            if scale < .95:
                raise Fault("Target receding")
            stalls = stalls + 1 if scale < 1.015 else 0
            progress *= scale
            if stalls >= 2:
                raise Fault("No forward progress")
        raise Fault("Movement budget exhausted")

    def open_door(self, api):
        profile = self.session.profile
        if self.subject != "door" or self.distance() > 3.25 or Profile.read() != profile:
            raise Fault("Door out of reach or controls changed")
        if api.calls >= 6:
            raise Fault("No budget to verify an interaction")
        self.confirm()
        if self.session.bridge and self.session.bridge.has_signals is True:
            view = self.session.bridge.read("near")
            hit = view["hit"]
            if (view["signals"]["held"] != "air" or view["offhand"] != "air"
                    or not hit or not hit["id"].endswith("_door")
                    or not any(d["visible"] and d["wood"] and not d["open"]
                               and (d["x"], d["z"]) == (hit["x"], hit["z"])
                               and hit["y"] in (d["y"], d["y"]+1) for d in view["doors"])):
                raise Fault("Aim at a closed wooden door with both hands empty")
        self.session.progress("Opening the door", "Using")
        if profile.use == "key.mouse.right":
            self.session.check("use")
        elif KEY.fullmatch(profile.use) and profile.use not in profile.keys.values():
            self.session.press(profile.use, .065)
        else:
            raise Fault("Check the Minecraft Use binding in minecraft.toml")
        self.session.wait(.35)
        opened = world(self.session)
        if self.session.evidence:
            opened.save(self.session.evidence / "door-after-use.png", compress_level=1)
        if not panel_changed(self.frame, opened, self.target):
            raise Fault("Could not isolate a door movement. No retry.")
        self.session.progress("Checking that the door opened", "Verifying")
        verified, _ = api.verify(self.frame, self.target, opened, self.target, "door", "opened")
        if not verified:
            raise Fault("Could not confirm door opening")
        self.session.report("Door opened")


def navigate(session, api, frame, target, cmd, debug):
    if cmd.action not in {"face","approach"} or (cmd.action == "approach" and cmd.target not in LANDMARKS):
        raise Fault("Unsupported visual action")
    if cmd.after and (cmd.target, cmd.after) not in {("tree", "up"), ("door", "open")}:
        raise Fault("Unsupported follow-up")
    with closing(pointer(session)) as device:
        ctrl = Controller(session, device, frame, target, cmd.target, debug)
        ctrl.align(horizontal=cmd.action == "approach" and cmd.target == "house")
        ctrl.preview()
        if cmd.action == "face":
            session.progress(f"Checking the crosshair on the {cmd.target}", "Verifying")
            ok, ctrl.frame = api.verify(frame,target,ctrl.frame,ctrl.target,cmd.target,"arrive")
            if not ok:
                raise Fault("Could not verify the crosshair")
            ctrl.confirm()
            session.report(f"Facing the {cmd.target}")
        else:
            ctrl.approach(api, frame, target, cmd.after)
