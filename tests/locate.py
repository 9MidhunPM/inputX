"""Paid, input-free regression check of selected test-world frames only."""
import argparse
from unittest.mock import patch
from PIL import Image

from ix import luna
from ix.profile import ROOT
from ix.vision import preview

samples = {
    "bracket": ("bracket-tree/observed","tree"),
    "scene": ("bracket-tree/scene","tree"),
    "portrait": ("rejected-grass/face-before","tree"),
    "landscape": ("walk-long/approach-before","tree"),
    "path": ("road/portrait-pitched","path"),
    "door": ("door/approach-before","door"),
    "chest": ("chest/approach-before","chest"),
    "water": ("water-blue/observe-02-turn","water"),
    "bell": ("fountain-missed/observe-03-turn","water"),
}


class ObservationOnly:
    def check(self):
        pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("case", nargs="+", choices=samples)
    for case in parser.parse_args().case:
        file, subject = samples[case]
        frame = Image.open(ROOT/".local"/"proof"/(file+".png")).convert("RGB")
        api = luna.Perception(ObservationOnly())
        with patch.object(luna,"world",return_value=frame):
            try:
                if subject=="water":
                    folder = ROOT/".local"/"proof"/file.split("/")[0]
                    before=Image.open(folder/"before.png").convert("RGB")
                    # Pre-recorded game views, no command or motion possible.
                    target = luna.Target((630,825,740,887),(702,855),(699,882))
                    print(case, "confirmed",api.verify(before,target,frame,target,subject,"arrive")[0],flush=True)
                    continue
                description, target, _ = api.locate(frame,subject)
                print(case,description,target,flush=True)
                preview(frame,target,subject,ROOT/".local"/f"case-{case}.png")
            except luna.Fault as exc:
                print(case, "rejected", exc, flush=True)
