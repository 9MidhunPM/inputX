"""Real GPT-Live API smoke test. Synthetic speech only. Cannot inject inputs."""
import argparse
from http.client import HTTPSConnection
import json
from ix.luna import api_key
from contextlib import closing
import time

from ix.live import Live, ACTIVE_PER_MINUTE
from ix.speech import Decoder
from tests.voice_fixture import synthesize


class Diagnostic(Live):
    def _receive(self,sock,timeout):
        kind = super()._receive(sock,timeout)
        if kind and kind != "session.output_audio.delta":
            print(round(time.monotonic()-self.start_clock,3),kind,repr(self.text),flush=True)
        return kind


def smoke(cases,trace=False):
    cost = 0
    with closing(Decoder()) as decoder:
        for phrase, expected in cases:
            pcm = synthesize(phrase)
            decoder.start()
            print("Synthetic speech", repr(phrase), flush=True)
            check = lambda: None
            with closing(Diagnostic() if trace else Live()) as client:
                client.start_clock = time.monotonic()
                client.start(check)
                start = time.monotonic()
                for j in range(0, len(pcm), 1600):
                    chunk = pcm[j:j+1600]
                    client.feed(chunk)
                    time.sleep(max(0, start+(j+len(chunk))/32000-time.monotonic()))
                    if decoder.feed(chunk):
                        break
                offline = decoder.finish()
                if trace:
                    print("Endpoint seconds", time.monotonic()-start,"queue", client.audio.qsize(), flush=True)
                command = client.finish(check)
                print("User transcript", repr(client.text), "→", repr(command), " • offline", repr(offline), flush=True)
                cost += client.seconds * ACTIVE_PER_MINUTE/60
                print("Running voice estimate", round(cost, 6), flush=True)
                if command != expected:
                    raise ValueError(f"Expected {expected!r}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", action="store_true", help="Check the project's voice model access without audio")
    parser.add_argument("--v1", action="store_true", help="Test GPT-Live 1")
    parser.add_argument("--trace",action="store_true")
    parser.add_argument("--suite", action="store_true", help="Paid tests, no game input")
    parser.add_argument("--checks", action="store_true", help="Mixed intent, house and stop, no game input")
    args = parser.parse_args()
    if args.models:
        connection = HTTPSConnection("api.openai.com", timeout=10)
        try:
            for name in ("", "/gpt-live-1.1", "/gpt-live-1", "/gpt-realtime-whisper", "/gpt-4o-mini-transcribe", "/gpt-6-luna"):
                connection.request("GET", "/v1/models"+name, headers={"Authorization":"Bearer "+api_key()})
                response = connection.getresponse()
                result = json.loads(response.read())
                print(name or "Voice models", response.status, flush=True)
                if not name:
                    print("Available model count", len(result.get("data",[])),flush=True)
                for item in sorted(model["id"] for model in result.get("data", [])):
                    if item.startswith(("gpt-", "whisper-", "tts-")) and len(item) < 65:
                        print(item, flush=True)
        finally:
            connection.close()
        raise SystemExit
    if args.v1:
        from ix.live import CONFIG
        CONFIG["model"] = "gpt-live-1"
    cases = [("jump","jump")]
    if args.suite:
        cases += [("could you please walk over to that tree","walk to that tree"),
                  ("do not jump",""), ("turn left and open a website",""), ("stop","stop")]
    if args.checks:
        cases = [("turn left and open a website",""), ("stop","stop"),
                 ("walk towards that house","walk towards that house")]
    smoke(cases,args.trace)
