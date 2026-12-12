"""QA only. Connect synthetic speech directly to the real PipeWire recorder.

Both nodes have autoconnect disabled. No physical mic, speakers, desktop mix,
persistent devices, default-source switches or simulated game state. Speech
is local. Visual cases enable Luna. The luna-health case sends a fixed
locally recognized request and permits only the player status readout.
"""
import argparse
from contextlib import closing, contextmanager
import json
import os
import re
import select
import subprocess
import sys
import time
from unittest.mock import patch

from ix.commands import parse
from ix.plans import split_plan
from ix.desktop import BINDINGS, VOICE_BIND, Fault, binding_map, repl, run
from ix.voice import microphone
from ix.speech import Decoder, RATE
from tests.voice_fixture import synthesize
from tests.live_bar import SHARED_CASES, SHARED_VISUAL, ShortcutKeyboard, wait_for
from tests.game_capture import Recording

PHRASES = {
    **SHARED_CASES,
    "jump": "jump", "face": "face that tree", "approach": "walk to that tree",
    "house": "walk until you reach that house", "describe": "what am i looking at",
    "path": "follow the visible path", "plant": "plant a tree", "craft": "craft planks",
    "turn": "turn right thirty degrees", "slot": "select slot two",
    "cancel": "jump", "negative": "do not jump", "spoken-stop": "stop",
    "timed": "move forward for three seconds", "busy-stop": "move forward for three seconds",
}
SEQUENCES = {
    "roundtrip": ("enter the house", "take me back outside"),
    "inventory": ("open inventory", "close inventory", "jump"),
    "build": ("place a block", "break that block"),
}
VISUAL = SHARED_VISUAL | {"face", "approach", "describe", "path", "house"}


def actions(text):
    if text == PHRASES["luna-health"]:
        return (parse("check my status"),)
    return tuple(parse(step) for step in split_plan(text))


def phrases(case):
    if case in SEQUENCES:
        return SEQUENCES[case]
    if case == "cancel":
        return ()
    if case == "jump":
        return ("jump", "jump")
    return (PHRASES[case],)


def speech(text):
    return synthesize(text, voice="en-us")


def app_args(args):
    options = ["inputx", "--voice", "--evidence"]
    if not args.hands_free:
        options.append("--single")
    if args.case in VISUAL:
        options.extend(["--vision", "--debug"])
    return options


@contextmanager
def feed_pcm(audio, *, continuous=False):
    name = f"inputx-test-{os.getpid()}"
    def flags(suffix):
        return ["--target", "0", "-P", json.dumps({"node.name":name+suffix,"node.autoconnect":False})]
    def port(suffix, direction):
        ports = run(["pw-link", direction]).splitlines()
        return next((p.strip() for p in ports if p.strip().startswith(name+suffix+":")), "")
    args = ["pw-play", *flags("-out"), "--rate","16000","--channels","1","--raw","--format","s16","-"]
    with microphone(source_args=flags("-in"), continuous=continuous) as fd, tempfile_audio(audio) as file:
        if continuous:
            # Leave enough silence for three full command deadlines. Set the
            # size before pw-play opens the stream in case it caches the size.
            file.truncate(2 * RATE * 360)
        with subprocess.Popen(args, stdin=file) as player:
            try:
                wait_for(lambda: port("-in","-i") and port("-out","-o"), "isolated test ports", 1.3)
                out, source = port("-out","-o"), port("-in","-i")
                if not (out and source):
                    raise Fault("Isolated ports disappeared")
                run(["pw-link", out, source])
                print("Linked test tone only", out, "→", source, flush=True)
                yield fd, file.fileno()
            finally:
                if player.poll() is None:
                    player.terminate()


@contextmanager
def tempfile_audio(data):
    fd = os.memfd_create("Synthetic English")
    with os.fdopen(fd, "wb+") as f:
        f.write(data)
        f.seek(0)
        yield f


def check_pipewire():
    with closing(Decoder()) as decoder, feed_pcm(speech("jump")) as (fd, _):
        decoder.start()
        limit = time.monotonic() + 5
        while time.monotonic() < limit and select.select([fd],[],[],.9)[0]:
            data = os.read(fd,1600)
            if not data or decoder.feed(data):
                break
        word = decoder.finish()
        print("PipeWire heard", repr(word), flush=True)
        if word != "jump":
            raise Fault("Voice check failed")


def child(args):
    import ix.__main__
    import ix.voice
    if not args.arm or not re.fullmatch("[0-9a-f]+", args.arm):
        raise Fault("An exact single-player window ID is required for voice QA")
    if args.hands_free:
        return hands_free_child(args)
    audio = bytes(2 * RATE) + speech(PHRASES[args.case])
    listen = ix.voice.listen
    @contextmanager
    def source():
        with feed_pcm(audio) as (fd, _):
            if args.case == "cancel":
                os.write(args.report, b"on")
            yield fd
    def checked(session, *params, **kwargs):
        if session.state.window != args.arm:
            raise Fault("Voice test selected another window")
        text = listen(session, *params, **kwargs)
        if args.case == "cancel" or (args.case == "negative" and text):
            raise Fault("Unexpected command from negative or cancelled utterance")
        if args.case != "negative" and (not text or actions(text) != actions(PHRASES[args.case])):
            raise Fault("Unexpected transcription. Test command blocked.")
        os.write(args.report, b"ok")
        return text
    with patch("ix.voice.microphone", source), patch("ix.voice.listen", checked), \
            patch("ix.speaker.load", return_value=None):
        sys.argv = app_args(args)
        return ix.__main__.main()


def hands_free_child(args):
    """Keep a single isolated stream open while real commands run."""
    import ix.__main__
    from ix.handsfree import Listener

    expected = phrases(args.case)
    plans = [actions(text) for text in expected]
    clips = [speech(text) for text in expected]
    interruption = speech("stop" if args.case == "busy-stop" else "jump") if args.case in {"timed","busy-stop"} else None
    listen, execute = Listener.listen, ix.__main__.execute
    index = 0
    stream = placed = None
    completed = 0

    @contextmanager
    def source(*, continuous):
        nonlocal stream
        if not continuous or stream is not None:
            raise Fault("Expected one continuous microphone")
        try:
            # Write each utterance into the silent memfd ahead of pw-play's
            # read position only when the guarded listener is ready for it.
            with feed_pcm(b"", continuous=True) as (fd, stream):
                os.write(args.report, b"O")
                yield fd
        finally:
            os.write(args.report, b"X")

    def observed(session, cmd, image, options):
        nonlocal completed, placed
        if (not index or not 0 <= completed < len(plans[index-1])
                or cmd != plans[index-1][completed]):
            completed = -1
            raise Fault("Unexpected action during voice test")
        if args.case == "build":
            if not session.bridge:
                raise Fault("Build test requires the InputX Fabric companion")
            view = session.bridge.read("block")
            hit = view["hit"]
            if not hit:
                raise Fault("No block under the crosshair")
            if cmd.action == "place":
                placed = (view["world"], hit["x"], hit["y"]+1, hit["z"], view["heldBlock"])
            elif placed != (view["world"], hit["x"], hit["y"], hit["z"], hit["id"]):
                raise Fault("Crosshair moved away from the test block. Break blocked.")
        if interruption:
            pos = os.lseek(stream, 0, os.SEEK_CUR) + RATE
            if os.pwrite(stream, interruption, pos) != len(interruption):
                raise Fault("Incomplete busy speech injection")
        execute(session, cmd, image, options)
        completed += 1

    def checked(listener):
        nonlocal index, completed
        if listener.session.state.window != args.arm:
            raise Fault("Voice test selected another window")
        if index:
            if completed != len(plans[index-1]):
                raise Fault("Command skipped before returning to listening")
            if args.case in {"roundtrip", "journey"} and (listener.session.memory.entry is not None) != (index == 1):
                raise Fault("Doorway memory didn't reflect the verified crossing")
            if args.case == "inventory" and listener.session.inventory_open != (index == 1):
                raise Fault("Unexpected inventory state after voice command")
            os.write(args.report, b"D")
            completed = 0
        if index < len(clips):
            delay = 3 if not index else 1
            pos = os.lseek(stream, 0, os.SEEK_CUR) + 2 * RATE * delay
            if os.pwrite(stream, clips[index], pos) != len(clips[index]):
                raise Fault("Incomplete synthetic speech")
        text, frame = listen(listener)
        if (index >= len(expected) or not text or actions(text) != plans[index]
                or args.case in {"house", "luna-health"} and text != expected[index]):
            raise Fault(f"Unexpected hands-free result {text!r}. Command blocked.")
        index += 1
        print("Recognized locally", repr(text), flush=True)
        os.write(args.report, b"S" if text == "stop" else b"J")
        return text, frame

    with patch("ix.voice.microphone", source), patch.object(Listener, "listen", checked), \
            patch("ix.speaker.load", return_value=None), \
            patch.object(ix.__main__, "execute", observed):
        sys.argv = app_args(args)
        return ix.__main__.main()


def hands_free_test(args, reader, status, shown, focused, press):
    def expect(events, timeout=3):
        deadline = time.monotonic() + timeout
        for marker in events:
            if not select.select([reader], [], [], max(0, deadline-time.monotonic()))[0]:
                raise Fault("Timed out waiting for hands-free marker " + chr(marker))
            if os.read(reader, 1) != bytes([marker]):
                raise Fault("Unexpected hands-free marker. Expected " + chr(marker))

    expect(b"O", 5)
    if (select.select([reader], [], [], 1.4)[0] or not status().startswith("voice/")
            or not shown() or not focused()):
        raise Fault("Unexpected activity or focus loss during silence")
    print("Microphone open, listening during silence", flush=True)
    if args.case in {"cancel", "spoken-stop"}:
        if args.case == "cancel":
            press("stop")
        else:
            expect(b"S", 15)
        expect(b"X")
    else:
        for phrase in phrases(args.case):
            expect(b"J", 15)
            task = actions(phrase)[0].action
            def held():
                state = status()
                if state.startswith("idle/") or state == "absent":
                    raise Fault("Stopped before " + task)
                return state.startswith("running/") and not state.endswith("/-")
            if task in {"jump", "enter", "exit"} or args.case in {"timed","busy-stop"}:
                wait_for(held, f"{task} key down", 6)
            if args.case in {"timed","busy-stop"}:
                start = time.monotonic()
                wait_for(lambda: status().endswith("/-"), "forward released", 4)
                duration = time.monotonic() - start
                print(f"Observed forward key held for {duration:.2f}s", flush=True)
                if args.case == "busy-stop":
                    if not .25 <= duration < 2.8:
                        raise Fault("Stop did not interrupt the timed action")
                    expect(b"X")
                    wait_for(lambda: status()=="idle/stopped/-" and shown() and focused(), "spoken stop")
                    print("Busy stop interrupted forward and released controls", flush=True)
                    return
                if not 2.8 < duration < 3.2:
                    raise Fault("Timed action did not last three seconds")
            expect(b"D", 95 if args.case in VISUAL else 25)
            wait_for(lambda: status()=="voice/listening/-" and shown() and focused(),
                     f"{task} released, listening again")
            print("Completed", phrase, "and resumed listening", flush=True)
            if args.case == "timed":
                if select.select([reader], [], [], 1.25)[0] or status() != "voice/listening/-":
                    raise Fault("Speech from the busy period was replayed")
                print("Ignored jump during movement, no action queued", flush=True)
        press("voice")
        wait_for(lambda: status()=="armed/mic-off/-" and shown(), "mic off, ready for commands")
        expect(b"X")
        print("Super+Shift+] closed the microphone and kept the session ready", flush=True)
        press("stop")
    wait_for(lambda: status()=="idle/stopped/-" and shown() and focused(), "stopped with all keys released")
    print("Hands-free check passed, no inputs held, microphone closed and Minecraft focused", flush=True)
    time.sleep(.75)


def test(args):
    if not args.arm or not re.fullmatch("[0-9a-f]+", args.arm) or binding_map(True) or not os.geteuid():
        raise Fault("Select one single-player window and stop any existing InputX")
    def focused():
        return repl(f'''local w=hl.get_active_window()
        return tostring(w and w.class=="com.mojang.minecraft" and w.stable_id=="{args.arm}"
                    and w.title:match("^Minecraft%*? .+ %- Singleplayer$")~=nil)''') == "true"
    def status():
        return repl('if __inputx then return __inputx.phase .. "/" .. __inputx.reason .. "/" .. (__inputx.key or "-") end return "absent"')
    def shown():
        return repl('''for _,l in ipairs(hl.get_layers()) do
            if l.mapped and l.namespace=="inputx-voice" and l.keyboard_interactivity==0 then return "shown" end
            end return "no"''')=="shown"
    if not focused():
        raise Fault("Focus the selected single-player game")
    kb = ShortcutKeyboard()
    def press(chord):
        if not focused():
            raise Fault("Lost the game")
        kb.chord(chord)
    recording = None
    reader, writer = os.pipe()
    app = subprocess.Popen([sys.executable,"-m","tests.voice_game","--child",args.case,"--arm",args.arm,
                            "--report",str(writer)] + (["--hands-free"] if args.hands_free else []),
                           pass_fds=(writer,))
    os.close(writer)
    try:
        bindings = {k:[v] for k,v in (BINDINGS | VOICE_BIND).items()}
        wait_for(lambda: status()=="idle/ready/-" and binding_map(True)==bindings and shown(), "voice startup", 6)
        if args.record:
            recording = Recording(args.arm, focused, "voice-"+args.case, overlay=True)
            recording.thread.start()
        press("voice")
        wait_for(lambda: status().startswith("voice/") and shown() and focused(),
                 "Super+Shift+] to open voice from idle in the selected game", 7)
        print("Voice layer is noninteractive and game focused", focused(), flush=True)
        if args.hands_free:
            return hands_free_test(args, reader, status, shown, focused, press)
        if args.case == "cancel":
            if not select.select([reader],[],[],17)[0] or os.read(reader,2) != b"on":
                raise Fault("The microphone did not open")
            time.sleep(.45)
            press("stop")
        elif args.case!="spoken-stop":
            observed = set()
            def complete():
                state=status()
                if state.startswith("idle/") or state=="absent":
                    raise Fault("Stopped early "+state)
                key = state.rsplit("/",1)[-1]
                if key != "-" and key not in observed:
                    print("Observed held control", key, flush=True)
                    observed.add(key)
                return state.startswith("armed/") and shown() and focused()
            wait_for(complete, "completion", 80)
            if args.case in {"jump", "combo"} and not observed:
                raise Fault("No jump key observed")
            if args.case == "negative" and observed:
                raise Fault("Unexpected control during negative test")
            time.sleep(.85)
            press("stop")
        wait_for(lambda: status()=="idle/stopped/-" and shown(), "stopped with status visible",
                 20 if args.case == "spoken-stop" else 3)
        if args.case != "cancel" and (not select.select([reader],[],[],.2)[0] or os.read(reader, 2) != b"ok"):
            raise Fault("No verified speech result")
        print("No inputs held, stop indicator visible, Minecraft focused", focused(), flush=True)
        time.sleep(.9)
    finally:
        time.sleep(.18)  # allow child to report the stop reason
        app.terminate()
        os.close(reader)
        app.wait(timeout=14)
        kb.sock.close()
        if recording:
            recording.finish()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("case", choices=tuple(PHRASES) + tuple(SEQUENCES), nargs="?", default="jump")
    parser.add_argument("--arm", help="Exact foreground single-player stable ID for live tests")
    parser.add_argument("--pipewire", action="store_true")
    parser.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--report", type=int, help=argparse.SUPPRESS)
    parser.add_argument("--record", action="store_true")
    parser.add_argument("--hands-free", action="store_true",
                        help="Use one continuous isolated stream for local speech recognition")
    opt = parser.parse_args()
    if opt.hands_free and opt.case == "negative":
        parser.error("negative requires single-command mode")
    if (opt.case in SEQUENCES or opt.case in {"timed","busy-stop","luna-health"}) and not opt.hands_free:
        parser.error(f"{opt.case} requires --hands-free")
    if opt.pipewire:
        check_pipewire()
    elif opt.child:
        child(opt)
    else:
        test(opt)
