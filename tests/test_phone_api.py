"""Wire contract, QR privacy and a real TLS handshake over an unnamed Unix socket pair."""
from contextlib import contextmanager
import io
import json
import os
from pathlib import Path
import shutil
import socket
import ssl
import subprocess
import tempfile
from threading import Thread
import unittest
from unittest.mock import Mock, patch

from ix import phone_api as api
from ix import phone_terminal as terminal
from ix.desktop import Fault
from tests.phone_mock import ORIGIN, Backend


class Protocol(unittest.TestCase):
    def test_only_strict_https_origins(self):
        for text, expected in (
            ("https://example.invalid", "https://example.invalid"),
            ("https://DEMO.example.invalid:443/", "https://demo.example.invalid"),
            ("https://[::1]:8443","https://[::1]:8443"),
            ("https://127.0.0.1:443","https://127.0.0.1"),
        ):
            self.assertEqual(api.origin(text),expected)
        for value in ("",None,True,"http://host","https://","//host","host","https://a b","https://a.b?",
                      "https://host#fragment","https://user:pass@host","https://host:99999","https://-a.b",
                      "https://host:0","https://1.2.3","https://127.0.0.2000","https://host/path",
                      "https://host//","https://host\n","https://é.invalid","https://host\\other",
                      "https://[::1","https://[1:2:3]","https://host%2ecom","https://host:","https://a..b"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                api.origin(value)

    def test_strict_sessions_and_commands(self):
        ok = dict(hostToken="x"*43,pairToken="y"*43,expiresIn=900)
        for change in (dict(hostToken=ok["pairToken"]),dict(pairToken="short"),dict(expiresIn=901),
                       dict(expiresIn=False),dict(expiresIn=0),dict(hostToken="z"*33+"\r\n"),
                       dict(phoneToken="unexpected"),dict(pairToken=None)):
            with self.assertRaises(ValueError):
                api._parse("session",ok|change)
        raw = dict(id="abc-1",action="TREE",remainingMs=1200)
        for change in (dict(id=""),dict(action="TREE\n"),dict(id=False),dict(id=[]),dict(id="a"*193),
                       dict(id="bad\r\nheader"),dict(action="tree"),dict(action="ARM"),dict(action={}),
                       dict(action="walk to that tree"),dict(action="SHELL"),dict(key="W"),dict(x=0),
                       dict(remainingMs=True),dict(remainingMs=3001),dict(remainingMs=1.2),
                       dict(remainingMs=-1),dict(remainingMs="3000")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                api._parse("poll",dict(paired=True,command=raw|change))
        for poll in ({},[],None,dict(paired=False,command=raw),dict(paired=1,command=None),
                     dict(paired=True,command=None,hostToken="token")):
            with self.assertRaises(ValueError):
                api._parse("poll",poll)
        for ack in ({"ok":False},{"ok":1},{"ok":True,"next":raw},{}):
            with self.assertRaises(ValueError):
                api._parse("result",ack)

    def test_wire_errors_do_not_expose_untrusted_secrets(self):
        backend = Mock()
        backend.post.side_effect = RuntimeError("opaque confidential response")
        with self.assertRaises(api.RelayError) as failure:
            api.Relay(ORIGIN,backend).session()
        self.assertNotIn("confidential",str(failure.exception))
        self.assertNotIn("private",repr(api.SessionKeys("private","private",900)))
        self.assertNotIn("private",repr(api.Command("private","AHEAD",10)))
        backend.post.reset_mock()
        relay = api.Relay(ORIGIN,backend)
        for msg in ("a"*97,"a\nb","bad\x1b"):
            with self.assertRaises(api.RelayError):
                relay.result("x"*43,"id","running",msg)
        backend.post.assert_not_called()


class QR(unittest.TestCase):
    def setUp(self):
        self.url = ORIGIN+"/#pair="+"x"*43

    def test_scannable_terminal_qr_without_external_process(self):
        try:
            import cv2
            import numpy as np
        except ImportError:
            self.skipTest("OpenCV optional QR verification")
        url = "https://a-longer-example-companion-host.invalid/#pair="+"x"*43
        if terminal.matrix(url) is None:
            self.skipTest("libqrencode not installed")
        with patch("subprocess.Popen",side_effect=AssertionError("No QR subprocess")):
            art = terminal.render(url, 80, 24)
        self.assertNotIn("#pair",art)
        self.assertLessEqual(len(art.splitlines()),23)
        pixels = []
        for line in art.splitlines():
            values = [" ▀▄█".index(ch) for ch in line.removeprefix("\x1b[30;107m").removesuffix("\x1b[0m")]
            pixels.extend([[v&1 for v in values], [v>>1 for v in values]])
        img = np.kron(255-255*np.array(pixels,dtype=np.uint8),np.ones((8,8),dtype=np.uint8))
        self.assertTrue(cv2.QRCodeDetector().detectAndDecode(img)[0] == url)

    def test_private_link_fallback_is_erased_and_never_sent_to_logs(self):
        stream = io.StringIO()
        out = terminal.PrivateTerminal()
        out._window = (1,2,3)
        with patch.object(out,"_display",return_value=out._window), patch.object(terminal,"matrix",return_value=None), \
                patch("sys.stdout",stream), patch.object(stream,"fileno",return_value=5), \
                patch("os.get_terminal_size",return_value=(80,25)):
            out.show(self.url)
            out.clear()
            out.clear()
        text = stream.getvalue()
        self.assertTrue(text.startswith("\x1b[?1049h"))
        self.assertTrue(text.endswith("\x1b[?1049l"))
        self.assertEqual(text.count("#pair="),1)
        self.assertIn("\x1b[2J",text.split("#pair=")[1])

    def test_redirected_output_and_a_mirrored_screen_cannot_reveal_a_code(self):
        out = terminal.PrivateTerminal()
        stream = io.StringIO()
        with patch("sys.stdout",stream), self.assertRaises(Fault):
            out.prompt()
        self.assertFalse(stream.getvalue())
        with patch.object(out,"_tty",return_value=True), patch("ix.phone_terminal.hypr_json",
                return_value=[{"mirrorOf":"eDP-1"}]), self.assertRaises(Fault):
            out._display()

    def test_projector_window_switch_and_focus_loss_during_pairing(self):
        out = terminal.PrivateTerminal()
        monitors = [dict(id=0,name="eDP-1"),dict(id=1,name="HDMI-A-1")]
        window = dict(stableId="abc",monitor=0,pid=123)
        def query(name):
            return monitors if name == "monitors" else window
        with patch.object(out,"_tty",return_value=True), patch("ix.phone_terminal.hypr_json",query):
            out._window = out._display()
            window["monitor"] = 1
            with self.assertRaises(terminal.PairingError):
                out.show(self.url)
            self.assertFalse(out._visible)
            window.update(monitor=0,stableId="other")
            out._visible = True
            with self.assertRaises(terminal.PairingError):
                out.check()

    def test_switch_to_the_game_erases_qr_and_bounds_inflight_confirmation(self):
        out = terminal.PrivateTerminal()
        out._window = ("terminal", 123, 0)
        out._visible = True
        game = {"stableId":"abc","monitor":0,"class":"com.mojang.minecraft",
                "title":"Minecraft 26.4 - Singleplayer"}
        def query(name):
            return [dict(id=0,name="eDP-1")] if name == "monitors" else game
        with (patch.object(out,"_tty",return_value=True), patch("ix.phone_terminal.hypr_json",query),
              patch("sys.stdout",io.StringIO()) as stream,
              patch("ix.phone_terminal.time.monotonic",side_effect=[10.,12.,13.1])):
            with self.assertRaises(terminal.PairingError):
                out._display()
            out.check()
            self.assertTrue(stream.getvalue().endswith("\x1b[?1049l"))
            self.assertFalse(out._visible)
            out.check()
            with self.assertRaisesRegex(terminal.PairingError,"not confirmed"):
                out.check()
            out.clear()
            self.assertIsNone(out._handoff_by)


@unittest.skipUnless(shutil.which("openssl"),"OpenSSL CLI unavailable")
class Wire(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        cert, key = root/"public.pem", root/"ephemeral.key"
        subprocess.run(["openssl","req","-x509","-nodes","-newkey","rsa:2048","-days","1",
                        "-keyout",key,"-out",cert,"-subj","/CN=companion.invalid",
                        "-addext","subjectAltName=DNS:companion.invalid"],
                       check=True,capture_output=True,env={"PATH":os.defpath})
        cls.context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        cls.context.load_cert_chain(cert,key)
        cls.cert = cert

    @contextmanager
    def connections(self, respond):
        # No bound address, no listener and no internet. The normal HTTPS client
        # and its TLS implementation still perform the entire handshake.
        class PairSocket(socket.socket):
            def setsockopt(self, level, option, *args):
                if (level, option) != (socket.IPPROTO_TCP, socket.TCP_NODELAY):
                    return super().setsockopt(level, option, *args)
        workers, errors, routes = [], [], []
        def answer(server, requests):
            try:
                with server, self.context.wrap_socket(server,server_side=True) as tls, tls.makefile("rb") as f:
                    while (head := f.readline().decode().strip()):
                        headers = {}
                        while (line := f.readline().decode().strip()):
                            name, value = line.split(":",1)
                            headers[name.casefold()] = value.strip()
                        data = (None if head.startswith("GET ") else
                                json.loads(f.read(int(headers["content-length"]))))
                        requests.append(head.split()[1])
                        status, media, cache, payload, keep = respond(head,headers,data)
                        mode = "keep-alive" if keep else "close"
                        reply = (f"HTTP/1.1 {status} Mock\r\nContent-Type: {media}\r\n"
                                 f"Cache-Control: {cache}\r\nContent-Length: {len(payload)}\r\n"
                                 f"Location: https://other.invalid/path\r\nConnection: {mode}\r\n\r\n")
                        tls.sendall(reply.encode("ascii")+payload)
                        if not keep:
                            break
            except (ssl.SSLError,ConnectionError):
                pass  # Expected on failed trust or hostname checks.
            except Exception as error:
                errors.append(error)
        def connect(address, timeout, source_address=None):
            peer, server = socket.socketpair()
            client = PairSocket(fileno=peer.detach())
            client.settimeout(timeout)
            server.settimeout(2)
            requests = []
            routes.append(requests)
            worker = Thread(target=answer,args=(server,requests),daemon=True)
            workers.append(worker)
            worker.start()
            return client
        with patch("socket.create_connection",side_effect=connect):
            try:
                yield routes
            finally:
                for worker in workers:
                    worker.join(3)
                    self.assertFalse(worker.is_alive())
                if errors:
                    raise errors[0]

    def exchange(self, payload, *, status=200, media="application/json", cache="no-store", trusted=True,
                 url=ORIGIN, call=None):
        seen = []
        def answer(head, headers, data):
            seen.append((head,headers,data))
            return status, media, cache, payload, False
        relay = api.Relay(url)
        if trusted:
            relay.transport.context.load_verify_locations(cafile=self.cert)
        with self.connections(answer) as routes, \
                patch.dict(os.environ,{"OPENAI_API_KEY":"must-never-leave", "HTTPS_PROXY":"invalid"}):
            try:
                result = call(relay) if call else relay.session()
            finally:
                relay.close_connection()
                self.assertEqual(len(routes),1)
        return result,seen

    def test_verified_https_host_and_mock_phone_walk_to_tree_then_return_home(self):
        from tests.phone_world import Simulation
        bus = Backend()
        def answer(head, headers, data):
            method, path, _ = head.split()
            auth = headers.get("authorization")
            token = auth.removeprefix("Bearer ") if auth else None
            response = bus.request(method,path,data,token)
            keep = headers.get("connection") != "close"
            return 200, "application/json", "no-store", json.dumps(response).encode(), keep
        sim = Simulation(bus)
        sim.link.relay = api.Relay(ORIGIN)
        sim.link.relay.transport.context.load_verify_locations(cafile=self.cert)
        with self.connections(answer) as routes, sim:
            sim.arm()
            for action in ("AHEAD","TREE","HOME"):
                self.assertEqual(sim.result(action)["state"],"done")
                if action == "TREE":
                    self.assertLessEqual(10.5-sim.game.motion.z,3.25)
            self.assertLess(abs(sim.game.motion.z-.5),.55)
            sim.phone.press("STOP")
            sim.join()
        self.assertFalse(bus.sessions)
        self.assertEqual(bus.results[-1]["state"],"stopped")
        polling = [r for r in routes if "/api/ix/poll" in r]
        self.assertEqual(len(polling),1)
        self.assertGreater(len(polling[0]),4)
        self.assertEqual(polling[0][0], "/api/ix/session")
        self.assertEqual(set(polling[0][1:]), {"/api/ix/poll"})
        self.assertTrue(all(len(r)==1 for r in routes if r != polling[0]))

    def test_all_seven_routes_over_tls_with_isolated_test_roles(self):
        from ix.phone_check import check
        bus = Backend(phone_timeout=3)
        def answer(head, headers, data):
            method, path, _ = head.split()
            if method == "GET":
                self.assertEqual(path,"/api/ix/status")
                self.assertNotIn("content-length",headers)
                self.assertIsNone(data)
            auth = headers.get("authorization")
            self.assertEqual(bool(auth),path not in {"/api/ix/session","/api/ix/pair"})
            response = bus.request(method,path,data,auth.removeprefix("Bearer ") if auth else None)
            return 200,"application/json","no-store",json.dumps(response).encode(),headers.get("connection")!="close"
        relay = api.Relay(ORIGIN)
        phone = api.HTTPS(ORIGIN)
        for transport in (relay.transport,phone):
            transport.context.load_verify_locations(cafile=self.cert)
        with self.connections(answer) as routes:
            check(relay, phone, lambda _: None)
        self.assertEqual({p for conn in routes for p in conn},
                         {"/api/ix/"+s for s in ("session","pair","command","status","poll","result","end")})
        self.assertFalse(bus.sessions)
        self.assertEqual({r["action"] for r in bus.results},set(api.COMMANDS))
        self.assertEqual(bus.results[-1]["state"],"stopped")

    def test_unpublished_or_login_protected_session_has_actionable_error(self):
        for status in (302,401,403):
            with self.assertRaises(api.HTTPFailure) as failure:
                self.exchange(b'{"error":"keep private"}',status=status)
            self.assertEqual(failure.exception.status,status)
            self.assertIn("public Manus URL",str(failure.exception))
            self.assertNotIn("keep private",str(failure.exception))

    def test_tls_and_exact_host_routes(self):
        payload = json.dumps(dict(hostToken="x"*43,pairToken="y"*43,expiresIn=900)).encode()
        session, seen = self.exchange(payload,media="application/json; charset=utf-8",cache="private, no-store")
        self.assertEqual(seen[0][0],"POST /api/ix/session HTTP/1.1")
        self.assertEqual(seen[0][2],{})
        self.assertNotIn("authorization",seen[0][1])
        for name,body,payload,call in (
            ("poll",{"armed":True,"busy":False},b'{"paired":true,"command":null}',
             lambda r:r.poll(session.host,True,False)),
            ("result",dict(id="sample",state="done",message="Arrived"),b'{"ok":true}',
             lambda r:r.result(session.host,"sample","done","Arrived")),
            ("end",{},b'{"ok":true}',lambda r:r.end(session.host)),
        ):
            _,seen = self.exchange(payload,call=call)
            request,headers,submitted = seen[0]
            self.assertEqual(request,f"POST /api/ix/{name} HTTP/1.1")
            self.assertTrue(headers["authorization"]=="Bearer "+session.host)
            self.assertEqual(headers["content-type"],"application/json")
            self.assertNotIn("must-never-leave",str(headers)+str(submitted))
            self.assertEqual(submitted,body)

    def test_tls_rejects_untrusted_or_mismatched_certificates(self):
        for options in (dict(trusted=False), dict(url="https://other.invalid")):
            with self.assertRaisesRegex(api.RelayError,"TLS verification failed"):
                self.exchange(b"{}",**options)

    def test_redirects_bad_content_and_large_or_duplicate_json_are_refused(self):
        for options in (dict(status=302),dict(status=307),dict(status=404),dict(cache="public"),
                        dict(media="text/html"),dict(status=503)):
            with self.assertRaises(api.RelayError) as failure:
                self.exchange(b"private text",**options)
            self.assertIn("/api/ix/session",str(failure.exception))
            self.assertNotIn("private text",str(failure.exception))
        for payload in (b'{"ok":true,"ok":true}',b'x'*8193,b'\xff',b'{} trailing'):
            with self.assertRaises(api.RelayError):
                self.exchange(payload,call=lambda r:r.end("x"*43))
