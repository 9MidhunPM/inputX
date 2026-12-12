"""Interactive, local microphone check. No game, network, hotkeys or file recording."""
from contextlib import closing

from . import speaker
from .speech import Decoder, RATE
from .voice import resolve_turn


_EXAMPLES = ("turn left", "turn right", "look down", "dig down", "mine", "mine the dirt blocks")


def check(decoder, profile, pcm):
    """Show diagnostics only for an intentional test by the enrolled player."""
    if profile and not profile.matches(pcm):
        print("Voice focus skipped this speaker. Try your normal gaming distance.")
        return
    decoder.start()
    try:
        for start in range(0, len(pcm), RATE // 25):
            decoder.feed(pcm[start:start+RATE//25])
        local = decoder.finish()
        print("Command model  ", decoder.heard or "No clear words")
        result = resolve_turn(decoder, pcm, local, lambda: None, None, direct=True,
                              diagnostic=lambda text: print("Dictation      ", text or "No clear words"))
        if result.text:
            print("Needs Luna     " if result.natural else "Local command  ", result.text)
        else:
            print("Skipped        ", result.reason or "No complete command")
        return result.text
    finally:
        decoder.reset()


def run():
    print("Microphone check  •  Local only  •  Game controls disabled")
    print("Mute hands-free play before testing. Press Enter to speak, or type q to finish.")
    with closing(Decoder()) as decoder:
        decoder.prepare()
        profile = speaker.load()
        print("Voice focus on" if profile else "Voice focus off")
        index = 0
        while True:
            example = _EXAMPLES[index % len(_EXAMPLES)]
            answer = input(f'\nTry “{example}” or another command. Press Enter when ready. ')
            if answer.strip():
                return
            print("Listening…", flush=True)
            try:
                check(decoder, profile, speaker.record())
                index += 1
            except ValueError as error:
                print(error)
