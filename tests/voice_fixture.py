"""Opt-in public eSpeak NG fixture for recognition tests. No microphone access."""
import ctypes as ct
import json
import os
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

from ix.speech import download, DATA

ROOT = DATA.parent/"test-synth"
NAME = "espeakng_loader-0.2.4-py3-none-manylinux_2_17_x86_64.manylinux2014_x86_64.whl"
SHA = "08721baf27d13d461f6be6eed9a65277e70d68234ff484fd8b9897b222cdcb6d"


def setup():
    if ROOT.exists():
        return
    with urllib.request.urlopen("https://pypi.org/pypi/espeakng-loader/0.2.4/json", timeout=15) as response:
        entry = next(x for x in json.load(response)["urls"] if x["filename"] == NAME)
    if not entry["url"].startswith("https://files.pythonhosted.org/"):
        raise ValueError("Unexpected wheel source")
    with tempfile.TemporaryDirectory(dir=ROOT.parent) as temp:
        path = Path(temp)
        download(entry["url"], path/NAME, SHA)
        with zipfile.ZipFile(path/NAME) as archive:
            archive.extractall(path/"fixture")
        (path/"fixture").rename(ROOT)


def synthesize(phrase, rate=16000, voice="en-us", speed=153):
    """Generate signed, mono PCM in RAM, with brief leading and trailing silence."""
    lib = ct.CDLL(str(next(ROOT.rglob("libespeak-ng.so*"))))
    src = lib.espeak_Initialize(2, 0, os.fsencode(next(ROOT.rglob("espeak-ng-data")).parent), 0)
    if src <= 0 or lib.espeak_SetVoiceByName(voice.encode()) != 0:
        raise RuntimeError("Unable to initialize eSpeak NG")
    samples = bytearray()
    @ct.CFUNCTYPE(ct.c_int, ct.c_void_p, ct.c_int, ct.c_void_p)
    def collect(wav, count, _events):
        if wav and count:
            samples.extend(ct.string_at(wav, 2*count))
        return 0
    lib.espeak_SetSynthCallback(collect)
    lib.espeak_SetParameter(1, speed, 0)
    data = phrase.encode()
    if lib.espeak_Synth(data, len(data)+1, 0, 1, 0, 257, None, None):
        raise ValueError("Failed to synthesize speech")
    lib.espeak_Synchronize()
    lib.espeak_Terminate()
    pcm = subprocess.check_output(["ffmpeg","-nostdin","-loglevel","error","-f","s16le","-ar",str(src),
                                   "-ac","1","-i","pipe:0","-ar",str(rate),"-f","s16le","pipe:1"], input=samples)
    return bytes(rate//2) + pcm + bytes(rate*3)


if __name__ == "__main__":
    setup()
    print("Verified test synthesizer", flush=True)
    from ix.speech import Decoder
    model = Decoder()
    for say in sys.argv[1:] or ["jump","walk to that tree","turn left","stop","do not jump"]:
        audio = synthesize(say)
        model.start()
        for i in range(0, len(audio), 1600):
            if model.feed(audio[i:i+1600]):
                break
        print(repr(say), "->", repr(model.finish()), flush=True)
    model.close()
