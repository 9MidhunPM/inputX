"""Opt-in recording for live QA. Only the selected game surface is captured."""
from pathlib import Path
import subprocess
import tempfile
import threading
import time

from ix.desktop import run, Fault, hypr_json
from ix.profile import ROOT


class Recording:
    def __init__(self, target, focused, name, overlay=False):
        output = ROOT / ".local" / "proof"
        output.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.filename = output / f"{name}-{time.time_ns()}.mp4"
        self.target, self.focused = target, focused
        self.temp = tempfile.TemporaryDirectory(dir=output)
        self.directory = Path(self.temp.name)
        self.frames = []
        self.region = self.game_region() if overlay else None
        self.done = threading.Event()
        self.thread = threading.Thread(target=self.capture)

    def game_region(self):
        w = hypr_json("activewindow")
        if w.get("stableId") != self.target or w.get("class") != "com.mojang.minecraft":
            raise Fault("Lost the foreground game")
        x,y = w["at"]
        w,h = w["size"]
        return f"{x+12},{y+12} {w-24}x{h-24}"

    def capture(self):
        deadline = time.monotonic() + 60
        try:
            while not self.done.is_set() and time.monotonic() < deadline and self.focused():
                started = time.monotonic()
                name = f"{len(self.frames):05d}.jpg"
                if self.region and self.game_region() != self.region:
                    break
                selection = ["-g", self.region] if self.region else ["-T", self.target]
                run(["grim", *selection, "-t", "jpeg", "-q", "93", str(self.directory/name)])
                if self.region and (not self.focused() or self.game_region() != self.region):
                    break
                self.frames.append((started, name))
                self.done.wait(max(0, .058 - (time.monotonic()-started)))
        except (OSError, Fault) as exc:
            print("Recording stopped", exc, flush=True)

    def finish(self):
        self.done.set()
        self.thread.join()
        try:
            if len(self.frames) < 2:
                raise Fault("Too few game frames to save a recording")
            with (self.directory/"frames.ffconcat").open("w") as f:
                print("ffconcat version 1.0", file=f)
                for (start, name), (end, _) in zip(self.frames, self.frames[1:]):
                    print(f"file {name}\nduration {end-start:.6f}", file=f)
                print(f"file {self.frames[-1][1]}", file=f)
            subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-n", "-i", "frames.ffconcat",
                            "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2", "-fps_mode", "vfr",
                            "-an", "-c:v", "libx264", "-threads", "3", "-preset", "veryfast",
                            "-crf", "16", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(self.filename)],
                           cwd=self.directory, check=True, timeout=120)
            print(len(self.frames), "game frames recorded in", self.filename, flush=True)
        finally:
            self.temp.cleanup()
