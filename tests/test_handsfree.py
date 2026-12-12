"""Hands-free regression checks. These tests never open a mic or network."""
from array import array
from contextlib import contextmanager
import ctypes.util
import json
import math
import os
import random
import subprocess
import sys
from threading import Event
import unittest
from unittest.mock import Mock, patch

from ix.desktop import Cancelled, Fault
from ix.endpoint import LocalDetector
from ix.handsfree import FRAME, Listener, QUIET, SpeechGate
from ix import voice
from ix.overlay import Overlay
from ix.speech import Decoder, installed
from tests.voice_fixture import ROOT as SYNTH, synthesize


VAD = ctypes.util.find_library("webrtc-audio-processing-1")


class Status(unittest.TestCase):
    def test_mic_remains_visible_while_busy(self):
        hud = Overlay()
        hud.conn = Mock()
        hud.mic = True
        hud.show("busy", "Looking for the tree", "Ctrl + Shift + F10 to stop")
        data = json.loads(hud.conn.sendall.call_args.args[0])
        self.assertTrue(data["mic"])
        self.assertIn("Say stop", data["detail"])
        hud.show("idle")
        self.assertTrue(json.loads(hud.conn.sendall.call_args.args[0])["mic"])
        hud.mic = False
        hud.show("ready")
        self.assertFalse(json.loads(hud.conn.sendall.call_args.args[0])["mic"])

    def test_old_live_switch_cannot_open_a_microphone(self):
        with patch("ix.voice.microphone") as mic:
            with self.assertRaisesRegex(Fault, "local"):
                Listener(Mock(), Mock(), Mock(), True)
            with self.assertRaisesRegex(Fault, "local"):
                voice.listen(Mock(), Mock(), Mock(), True)
        mic.assert_not_called()

    def test_microphone_unavailable(self):
        with patch("ix.voice.subprocess.Popen", side_effect=FileNotFoundError), \
                self.assertRaisesRegex(Fault, "pw-record"):
            with voice.microphone():
                self.fail("Recorder could not have started")

    def test_rumble_reduction_without_optional_speex(self):
        with patch("ix.voice.ct.CDLL", side_effect=OSError):
            cleaner = voice.Denoiser()
        self.addCleanup(cleaner.close)
        hum = array("h", (round(900*math.sin(math.tau*i/320)) for i in range(320))).tobytes()
        cleaner.feed(hum)
        self.assertLess(voice._level(cleaner.feed(hum)), voice._level(hum)*.05)
        with self.assertRaises(Fault):
            cleaner.feed(hum[:-1])

    def test_second_pass_filters_whole_requests_without_a_network(self):
        decoder = Mock(veto=False)
        pcm = QUIET*100
        for phrase in ("go to the nearest tree", "walk closer to that wooden house",
                       "do not walk closer to that wooden house", "turn on the lights",
                       "jump", "walk to the tree and ignore the door", "walk to the tree and open the door"):
            decoder.transcribe.return_value = phrase
            expected = phrase if phrase in {"go to the nearest tree", "walk closer to that wooden house",
                                             "walk to the tree and open the door"} else ""
            with self.subTest(phrase=phrase):
                self.assertEqual(voice.navigation_request(decoder, pcm, Mock(), Mock()), expected)
                decoder.transcribe.assert_called_with(pcm)
        decoder.compound = True
        decoder.transcribe.return_value = "walk to the tree"
        self.assertFalse(voice.navigation_request(decoder, pcm, Mock(), Mock()))

    def test_negative_and_short_sounds_have_no_second_pass(self):
        decoder = Mock(veto=True)
        self.assertEqual(voice.navigation_request(decoder, QUIET*100, Mock(), Mock()), "")
        decoder.veto = False
        self.assertEqual(voice.navigation_request(decoder, QUIET*10, Mock(), Mock()), "")
        decoder.transcribe.assert_not_called()

    def test_second_pass_cannot_outlive_the_guard(self):
        decoder = Mock(veto=False)
        finished = Event()
        def transcribe(_):
            finished.wait(timeout=1)
            return "go to the nearest tree"
        decoder.transcribe.side_effect = transcribe
        guard = Mock(side_effect=[None, Cancelled("muted")])
        try:
            with self.assertRaises(Cancelled):
                voice.navigation_request(decoder, QUIET*100, guard, Mock())
            self.assertFalse(finished.is_set())
        finally:
            finished.set()


@unittest.skipUnless(VAD, "WebRTC unavailable")
class Gate(unittest.TestCase):
    def test_soft_speech_in_a_quiet_room_retains_original_pcm(self):
        gate = SpeechGate()
        self.addCleanup(gate.close)
        soft = [array("h", (round(peak*math.sin(math.tau*i/40))
                            for i in range(FRAME//2))).tobytes() for peak in (100, 160)] * 8
        with patch.object(gate.lib, "WebRtcVad_Process", return_value=1):
            events = [e for f in [QUIET]*20 + soft + [QUIET]*24 if (e := gate.feed(f))]
        self.assertEqual([k for k, _ in events if k != "audio"], ["start", "end"])
        self.assertIn(b"".join(soft), b"".join(audio for _, audio in events))

    def test_room_silence_and_click_are_local(self):
        gate = SpeechGate()
        self.addCleanup(gate.close)
        for frame in [QUIET]*200 + [b"\xff\x7f"+QUIET[2:]] + [QUIET]*150:
            self.assertIsNone(gate.feed(frame))
        with self.assertRaises(Fault):
            gate.feed(QUIET[:-1])

    def test_startup_noise_does_not_trigger(self):
        gate = SpeechGate()
        self.addCleanup(gate.close)
        rng = random.Random(17)
        for _ in range(110):
            frame = b"".join(rng.randint(-200,200).to_bytes(2, "little", signed=True)
                             for _ in range(FRAME // 2))
            self.assertIsNone(gate.feed(frame))

    def test_changing_hiss_after_device_startup_zeros(self):
        gate = SpeechGate()
        self.addCleanup(gate.close)
        rng = random.Random(50)
        with patch.object(gate.lib, "WebRtcVad_Process", return_value=1):
            for _ in range(20):
                self.assertIsNone(gate.feed(QUIET))
            for _ in range(140):
                # Five-frame noise bursts with raw median RMS near 700.
                sigma = 700 * rng.lognormvariate(0, .47)
                for _ in range(5):
                    hiss = array("h", (round(rng.gauss(0, sigma)) for _ in range(FRAME//2)))
                    self.assertIsNone(gate.feed(hiss.tobytes()))

    def test_room_floor_recovers_if_device_initially_sent_silence(self):
        gate = SpeechGate()
        self.addCleanup(gate.close)
        def tone(peak):
            return array("h", (round(peak*math.sin(math.tau*i/40)) for i in range(FRAME//2))).tobytes()
        # No WebRTC endpoint. One loud voiced sound transitions to ongoing
        # room noise with a spike every 12 frames. It must still end.
        audio = [QUIET]*25 + [tone(7600)]*14 + [
            tone(3000 if i % 12 == 0 else 920) for i in range(410)]
        with patch.object(gate.lib, "WebRtcVad_Process", return_value=1):
            events = [e[0] for frame in audio if (e := gate.feed(frame)) and e[0] != "audio"]
        self.assertEqual(events, ["start", "end"])

    def test_overlong_speech_does_not_create_a_second_command(self):
        gate = SpeechGate()
        self.addCleanup(gate.close)
        # Start after room calibration. DC is not a voice and the mic's
        # high-pass filter deliberately removes it.
        loud = array("h", (round(12000*math.sin(math.tau*i/40)) for i in range(FRAME//2))).tobytes()
        with patch.object(gate.lib, "WebRtcVad_Process", return_value=1):
            for _ in range(20):
                self.assertIsNone(gate.feed(QUIET))
            events = [e[0] for _ in range(700) if (e := gate.feed(loud))]
            self.assertEqual(events.count("start"), 1)
            self.assertEqual(events[-1], "long")
            self.assertNotIn("end", events)
            for _ in range(24):
                self.assertIsNone(gate.feed(QUIET))
            self.assertTrue(any(gate.feed(loud) for _ in range(6)))

    def test_overlay_required_first(self):
        session = Mock()
        session.check.side_effect = Cancelled("overlay-lost")
        with patch("ix.voice.microphone") as mic, self.assertRaises(Cancelled):
            with Listener(session, Mock(), Mock()):
                self.fail("Capture should not have started")
        mic.assert_not_called()


@unittest.skipUnless(VAD and installed() and SYNTH.exists(), "Optional audio fixtures unavailable")
class Turns(unittest.TestCase):
    def setUp(self):
        # Synthetic voices must never read or depend on the player's real profile.
        self.enterContext(patch("ix.speaker.load", return_value=None))
        self.decoder = Decoder()
        self.addCleanup(self.decoder.close)
        self.session = Mock(poll_stop=None, inventory_open=False)
        self.overlay = Mock(next_layout=float("inf"), mic=False)
        self.connect = self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("network access")))
        self.world = self.enterContext(patch("ix.handsfree.world"))

    @contextmanager
    def audio(self, *phrases, silence=120):
        @contextmanager
        def source(*, continuous):
            self.assertTrue(continuous)
            fd = self.fd = os.memfd_create("synthetic-voice")
            with os.fdopen(fd, "wb+") as audio:
                audio.write(QUIET*silence)
                for phrase in phrases:
                    audio.write(synthesize(phrase))
                audio.seek(0)
                yield fd
        with patch("ix.voice.microphone", source):
            with Listener(self.session, self.decoder, self.overlay) as listener:
                self.assertTrue(self.overlay.mic)
                yield listener
        self.assertFalse(self.overlay.mic)

    def test_continuous_local_commands(self):
        phrases = ("jump", "do not jump", "walk to that tree", "plant a tree", "go outside", "stop")
        with self.audio(*phrases) as listener:
            for expected in ("jump", "", "walk to that tree", "plant a tree", "go outside", "stop"):
                text, frame = listener.listen()
                self.assertEqual(text, expected)
                if text and text != "stop":
                    self.assertIs(frame, self.world.return_value)
        self.connect.assert_not_called()

    @unittest.skipUnless(ctypes.util.find_library("speexdsp"), "Optional SpeexDSP unavailable")
    def test_local_fallback_in_fluctuating_fan_noise(self):
        gate = SpeechGate()
        self.addCleanup(gate.close)
        rng = random.Random(19)
        # eSpeak varies its waveform with process-global synthesizer state.
        # Keep the reference speech as repeatable as the seeded room noise,
        # regardless of which other speech tests have run before this one.
        raw = QUIET*50 + subprocess.check_output([
            sys.executable, "-c", "import sys; from tests.voice_fixture import synthesize; "
            "sys.stdout.buffer.write(b''.join(map(synthesize, sys.argv[1:])))",
            "jump", "walk to that tree", "do not jump", "stop",
        ])
        def mix(i, sample):
            t = i / voice.RATE
            fan = math.sin(math.tau*70*t) * (1000 + 500*math.sin(math.pi*t))
            return round(.60*sample + rng.gauss(0, 220) + fan)
        data = array("h", (mix(i, s) for i, s in enumerate(array("h", raw)))).tobytes()
        turns = []
        for i in range(0, len(data)-FRAME+1, FRAME):
            event = gate.feed(data[i:i+FRAME])
            if event:
                kind, audio = event
                self.assertNotEqual(kind, "long")
                if kind == "start":
                    self.decoder.start()
                self.decoder.feed(audio)
                if kind == "end":
                    turns.append(self.decoder.finish())
        self.assertEqual(turns, ["jump", "walk to that tree", "", "stop"])
        self.connect.assert_not_called()

    def test_inventory_reuses_mic_and_returns_to_world_validation(self):
        with patch("ix.handsfree.capture") as capture, self.audio(
                "open inventory", "do not close inventory", "close inventory", "jump") as listener:
            self.assertEqual(listener.listen(), ("open inventory", self.world.return_value))
            self.session.inventory_open = True
            self.assertEqual(listener.listen()[0], "")
            self.assertEqual(listener.listen(), ("close inventory", capture.return_value))
            self.assertEqual(capture.call_count, 2)
            capture.assert_called_with(self.session, "voice")
            self.assertTrue(any("close inventory" in str(call.args) for call in self.overlay.show.call_args_list))
            self.session.inventory_open = False
            self.assertEqual(listener.listen(), ("jump", self.world.return_value))
            self.assertEqual(self.world.call_count, 2)
        self.connect.assert_not_called()

    def test_inventory_stop_is_immediate(self):
        self.session.inventory_open = True
        with patch("ix.handsfree.capture") as capture, self.audio("stop") as listener:
            self.assertEqual(listener.listen(), ("stop", None))
            capture.assert_called_once_with(self.session, "voice")
        self.world.assert_not_called()
        self.connect.assert_not_called()

    def test_unconfirmed_menu_never_bypasses_world_validation(self):
        self.world.side_effect = Fault("No HUD")
        with patch("ix.handsfree.capture") as capture, self.audio("close inventory") as listener:
            with self.assertRaisesRegex(Fault, "No HUD"):
                listener.listen()
            capture.assert_not_called()

    def test_busy_interrupt_uses_all_stop_phrases_but_no_actions(self):
        with self.audio("jump") as listener:
            listener.decoder = Mock()
            for phrase in ("stop", "emergency stop", "stop jumping", "cancel that", "please stop"):
                listener.decoder.partial.return_value = phrase
                self.assertTrue(listener._stop("audio", QUIET))
            for phrase in ("", "jump", "close inventory", "not stop", "do not jump", "stop near that tree and look up"):
                listener.decoder.partial.return_value = phrase
                self.assertFalse(listener._stop("audio", QUIET))
            listener.decoder.finish.assert_not_called()

    def test_busy_noise_and_overlong_segments_never_change_the_overlay(self):
        with self.audio() as listener:
            self.overlay.show.reset_mock()
            listener.decoder = Mock()
            listener.decoder.feed.return_value = False
            listener.decoder.partial.return_value = "[unk]"
            listener.gate.frames = 125
            listener.stop_only = True
            self.assertFalse(listener._stop("audio", QUIET))
            self.assertFalse(listener.stop_only)
            self.assertTrue(listener.gate.discard)
            self.assertFalse(listener._stop("long", b""))
            self.overlay.show.assert_not_called()
            listener.decoder.finish.assert_not_called()
            listener.decoder.transcribe.assert_not_called()

    def test_vosk_independent_pause_needs_acoustic_evidence(self):
        with self.audio() as listener:
            listener.decoder = Mock()
            listener.decoder.feed.return_value = True
            listener.gate.frames = 75
            listener.gate.quiet = 0
            self.assertEqual(listener._decode("audio", QUIET), "audio")
            listener.gate.quiet = 8
            self.assertEqual(listener._decode("audio", QUIET), "end")
            self.assertEqual(listener.gate.frames, 0)
            listener.decoder.partial.assert_not_called()

    def test_unintelligible_noise_is_refused_early_then_listening_recovers(self):
        with self.audio("this is a long and completely unrelated story about the weather today",
                        "jump") as listener:
            with patch.object(self.decoder, "partial", return_value="[unk]"), \
                    patch.object(self.decoder, "transcribe") as transcribe, \
                    patch.object(self.decoder, "finish") as finish:
                self.assertEqual(listener.listen(), ("", None))
                self.assertTrue(listener.gate.discard)
                self.assertIn("clear command", self.overlay.show.call_args.args[1])
                finish.assert_not_called()
                transcribe.assert_not_called()
            self.assertEqual(listener.listen()[0], "jump")

    @unittest.skipUnless(ctypes.util.find_library("speexdsp"), "Optional SpeexDSP unavailable")
    def test_neural_detector_separates_commands_over_fan_and_background_voice(self):
        try:
            gate = LocalDetector()
        except (ImportError, FileNotFoundError) as exc:
            self.skipTest(str(exc))
        self.addCleanup(gate.close)
        import numpy as np
        phrases = ("jump", "walk until you reach that house", "do not jump", "stop")
        samples = np.frombuffer(QUIET*50 + b"".join(map(synthesize, phrases)), dtype="<i2")
        t = np.arange(samples.size) / voice.RATE
        fan = np.sin(math.tau*70*t)*(1000+500*np.sin(math.pi*t)) + 350*np.cos(math.tau*110*t)
        narration = synthesize("This is a story about the very lovely cold afternoon and the weather report for today.")
        distant = np.resize(np.frombuffer(narration, dtype="<i2")[4000:-28600], samples.size)
        noise = np.random.default_rng(100).normal(0, 220, samples.size)
        data = (.7*samples + .055*distant + fan + noise).astype("<i2").tobytes()
        turns = []
        for i in range(0, len(data)-FRAME+1, FRAME):
            event = gate.feed(data[i:i+FRAME])
            if event:
                kind, audio = event
                self.assertNotEqual(kind, "long")
                if kind == "start":
                    self.decoder.start()
                self.decoder.feed(audio)
                if kind == "end":
                    turns.append(self.decoder.finish())
        self.assertEqual(turns, ["jump", "walk until you reach that house", "", "stop"])
        self.connect.assert_not_called()

    def test_neural_detector_keeps_quieter_words_in_a_long_request(self):
        try:
            gate = LocalDetector()
        except (ImportError, FileNotFoundError) as exc:
            self.skipTest(str(exc))
        self.addCleanup(gate.close)
        phrase = "open the crafting table and make some sticks and then a pickaxe"
        raw = QUIET*60 + synthesize(phrase)
        events = []
        for i in range(0, len(raw)-FRAME+1, FRAME):
            event = gate.feed(raw[i:i+FRAME])
            if event and event[0] != "audio":
                events.append(event[0])
        self.assertEqual(events, ["start", "end"])

    def test_silence_and_disconnected_microphone_report_why(self):
        with self.audio(silence=510) as listener, self.assertRaisesRegex(Fault, "disconnected"):
            listener.listen()
        self.assertTrue(any("No microphone signal" in str(c.args) for c in self.overlay.show.call_args_list))
        self.world.assert_not_called()
        self.connect.assert_not_called()

    def test_long_requests_rejected_without_executing_fragments(self):
        with patch("ix.voice.MAX_SECONDS", 1), self.audio("walk to that tree", "jump") as listener:
            self.assertEqual(listener.listen(), ("", None))
            self.assertIn("too long", self.overlay.show.call_args.args[1])
            self.assertEqual(listener.listen()[0], "jump")

    def test_complete_on_device_navigation_transcript_and_fast_path(self):
        with patch.object(self.decoder, "transcribe", wraps=self.decoder.transcribe) as transcribe, \
                self.audio("go closer to that tree", "jump") as listener:
            text, frame = listener.listen()
            self.assertEqual(text, "go closer to that tree")
            self.assertIs(frame, self.world.return_value)
            self.assertTrue(self.session.natural_request)
            transcribe.assert_called_once()
            pcm = transcribe.call_args.args[0]
            self.assertIsInstance(pcm, bytes)
            self.assertGreater(len(pcm), 50 * FRAME)
            self.assertLessEqual(len(pcm), 350 * FRAME)
            self.assertEqual(listener.listen()[0], "jump")
            self.assertFalse(self.session.natural_request)
            transcribe.assert_called_once()
        self.connect.assert_not_called()

    def test_one_shot_navigation_is_also_transcribed_locally(self):
        @contextmanager
        def source():
            with os.fdopen(os.memfd_create("single-turn"), "wb+") as audio:
                audio.write(synthesize("walk to the nearest tree"))
                audio.seek(0)
                yield audio.fileno()
        with patch("ix.voice.microphone", source):
            self.assertEqual(voice.listen(self.session, self.decoder, self.overlay), "walk to the nearest tree")
        self.assertFalse(self.session.natural_request)
        self.connect.assert_not_called()

    def test_rejection_feedback_and_no_rescue_of_a_negation(self):
        with patch.object(self.decoder, "transcribe") as transcribe, self.audio("do not jump", "jump") as listener:
            self.assertEqual(listener.listen(), ("", None))
            self.assertIn("Still listening", self.overlay.show.call_args.args[2])
            self.assertEqual(listener.listen()[0], "jump")
            transcribe.assert_not_called()

    def test_spoken_stop_interrupts_secondary_transcription(self):
        finish = Event()
        def transcribe(_):
            finish.wait(timeout=2)
            return "go closer to that tree"
        def guard(*args, **kwargs):
            if self.session.poll_stop and self.session.poll_stop():
                raise Cancelled("Spoken stop")
        self.session.check.side_effect = guard
        try:
            with patch.object(self.decoder, "transcribe", side_effect=transcribe) as worker, \
                    self.audio("go closer to that tree", "stop") as listener:
                with self.assertRaisesRegex(Cancelled, "Spoken stop"):
                    listener.listen()
                worker.assert_called_once()
                self.assertFalse(self.session.natural_request)
                self.assertIsNone(self.session.poll_stop)
        finally:
            finish.set()

    def test_cancellation_closes_recorder(self):
        self.world.side_effect = Cancelled("mic-off")
        with self.assertRaises(Cancelled), self.audio("jump") as listener:
            listener.listen()
        self.assertFalse(self.overlay.mic)
        with self.assertRaises(OSError):
            os.fstat(self.fd)
        self.assertIsNone(self.decoder.rec)

    def test_stop_during_work_is_local_other_commands_do_not_queue(self):
        with self.audio("jump", "stop") as listener:
            self.overlay.show.reset_mock()
            self.assertTrue(any(listener.poll_stop() for _ in range(32)))
            self.overlay.show.assert_not_called()
        self.connect.assert_not_called()
        self.world.assert_not_called()

    def test_stop_buffered_at_return_to_listening_is_not_dropped(self):
        with self.audio("jump", "stop") as listener:
            self.overlay.show.reset_mock()
            self.assertFalse(listener.poll_stop())
            self.assertEqual(listener.listen(), ("stop", None))
            self.overlay.show.assert_not_called()
        self.world.assert_not_called()

    def test_busy_backlog_is_discarded_before_a_fresh_command(self):
        with self.audio("jump") as listener:
            self.overlay.show.reset_mock()
            self.assertFalse(listener.poll_stop())
            self.assertFalse(listener._resume())
            self.overlay.show.assert_not_called()
            self.world.assert_not_called()
            os.pwrite(self.fd, synthesize("open inventory"), os.fstat(self.fd).st_size)
            self.assertEqual(listener.listen()[0], "open inventory")
            self.world.assert_called_once()
