"""In-memory compositor and Fabric endpoint. All game motion stays in this fixture."""
from contextlib import ExitStack
from dataclasses import replace
import math
from pathlib import Path
import tempfile
from threading import Event, Thread, get_ident
import time
from unittest.mock import Mock, patch

from PIL import Image

from ix import __main__ as app, home
from ix.desktop import Cancelled, Fault, State
from ix.profile import Profile
from ix.phone import Controller
from ix.phone_api import Relay
from ix.phone_link import PhoneLink
from tests.phone_mock import Backend, ORIGIN, Phone
from tests.test_home import Walker
from tests.test_signals import observation
from tests.test_travel import Motion


def wait_for(condition, timeout=4):
    deadline = time.monotonic()+timeout
    while time.monotonic() < deadline:
        value = condition()
        if value:
            return value
        time.sleep(.006)
    raise AssertionError("Timed out waiting for a simulated state")


def hud():
    # Synthetic hotbar edges exercise the normal first-person screen check.
    frame = Image.new("RGB", (480,320))
    for i in range(9):
        x = frame.width//2-90+20*i
        for point in ((x+10,frame.height-22), (x,frame.height-16)):
            frame.putpixel(point, (255,255,255))
    return frame


class Game:
    # Reuse the flat-ground inertia model from the local walking tests.
    def __init__(self):
        self.motion = Motion()
        self.state = State(6,"idle","-",0,"ready","-",False,False,"-")
        self.ready, self.moving, self.released = Event(), Event(), Event()
        self.ops = []
        self.owner = None
        self.blocked = False
        self.signal = None
        self.tick_delay = .001
        self.tree = dict(x=0,y=64,z=10,id="oak_log",height=5,aim=65.5,visible=True)
        self.gameplay = True
        self.show_tree = True
        self.connected = True
        self.calls = []

    def local_arm(self):
        if not self.ready.is_set() or self.state.phase != "idle":
            raise AssertionError("Only the local test operator can arm the paired game")
        self.state = State(7,"arming","abc",42,"phone","-",True,False,"abc")

    def interrupt(self, reason):
        if self.motion.held:
            self.motion.release(7,"up")
            self.released.set()
        self.state = State(self.state.epoch+1,"idle","-",0,reason,"-",False,False,"-")
        self.ready.clear()

    def rpc(self, epoch=-1, op="poll", key="", ms=0):
        assert get_ident() == self.owner
        self.ops.append(op)
        st = self.state
        if op in {"phone-close","stop","cancel"}:
            self.interrupt(op)
        elif epoch >= 0 and epoch != st.epoch:
            raise Cancelled("stale guard")
        elif op == "phone-ready":
            self.state = replace(st,reason="phone-paired")
            self.ready.set()
        elif op == "arm":
            assert st.phase=="arming"
            self.state = replace(st,phase="armed")
        elif op == "phone-run":
            assert st.phase=="armed" and st.focused and (key,ms)==("abc",42)
            self.state = replace(st,phase="running")
        elif op in {"hold","renew","leap"}:
            assert st.phase=="running" and st.focused
            self.motion.check(op,key,ms)
            self.state = replace(st,key=key)
            self.moving.set()
        elif op == "up":
            self.motion.release(epoch,op)
            self.released.set()
            self.state = replace(st,key="-")
        elif op == "finish":
            assert st.phase=="running" and not self.motion.held
            self.state = replace(st,phase="armed")
        else:
            assert op=="poll", op
        return self.state

    def window(self, target):
        assert target=="abc" and get_ident()==self.owner
        return hud() if self.gameplay else Image.new("RGB",(480,320))

    def connect(self, pid):
        assert pid == self.state.pid and get_ident() == self.owner
        self.connection = self.motion.connection
        self.connection.request = self.request
        self.connection.close = self.close
        self.connection.sock = object()
        self.connection.hud = None
        return self.connection

    def close(self):
        self.connection.sock = None

    def request(self, request):
        assert get_ident()==self.owner
        self.calls.append(request.split()[0])
        if not self.connected:
            self.close()
            raise Fault("private world disconnected")
        if self.motion.held:
            time.sleep(self.tick_delay)
        op = request.split()[0]
        if op == "aim":
            _, world, tick, dx, dy = request.split()
            assert (int(world),int(tick)) == (self.connection.world,self.connection.tick)
            self.motion.rotate(self.motion.yaw+float(dx),self.motion.pitch+float(dy))
            self.connection.tick += 1
            return dict(turning=False,yaw=self.motion.yaw,pitch=self.motion.pitch)
        assert op in {"near","state","pointed","terrain","trees","ground"}, op
        view = self.motion.read("terrain")
        raw = observation(view["tick"])
        signals = raw["signals"]
        signals.update(dimension="overworld",crosshair=dict(kind="block",id="oak_log",distance=2.5))
        if self.signal:
            self.signal(signals)
        raw.update(view, signals=signals,world=self.connection.world,save="a"*64,
                   terrainVersion=1,survivalVersion=1,doors=[],trees=[self.tree] if self.show_tree else [],
                   ground=self.motion.ground)
        self.motion.disturb(raw)
        if op=="terrain" and len(request.split())>1:
            coords = tuple(map(int,request.split()[1:4]))
            objects = [self.motion.ground] if request.endswith(" ground") else raw["trees"]
            obj = next((item for item in objects if tuple(item[k] for k in "xyz")==coords),None)
            if not obj:
                raise Fault("The selected point is gone")
            raw["focus"] = dict(obj,visible=True,aim=obj["y"]+1.5)
        return raw


class Console:
    def __init__(self,phone):
        self.phone = phone
        self.visible = False
        self.cleared = Event()
        self.shows = 0

    def prompt(self):
        pass

    def confirmed(self):
        return True

    def show(self, url):
        self.shows += 1
        self.visible = True
        self.phone.pair(url)

    def check(self):
        pass

    def clear(self):
        self.visible = False
        self.cleared.set()


class Simulation:
    def __init__(self,backend=None, *, mark=True):
        self.bus = backend or Backend()
        self.phone = Phone(self.bus)
        self.game = Game()
        self.terminal = Console(self.phone)
        self.link = PhoneLink(Relay(ORIGIN, self.bus))
        self.feed = Mock()
        self.ctrl = Controller(self.game, None, self.feed, app.act, self.link, self.terminal)
        self.error = None
        self.mark = mark
        self.stack = ExitStack()
        self.thread = Thread(target=self._work, name="simulated-desktop", daemon=True)

    def _work(self):
        self.game.owner = get_ident()
        try:
            self.ctrl.run()
        except BaseException as e:
            self.error = e

    def __enter__(self):
        with ExitStack() as stack:
            directory = Path(stack.enter_context(tempfile.TemporaryDirectory()))
            stack.enter_context(patch.object(home,"HOMES",directory/"homes"))
            if self.mark:
                Walker().mark()  # Local setup before pairing, never a phone choice.
            stack.enter_context(patch("ix.phone.location")).return_value.is_socket.return_value = True
            stack.enter_context(patch("ix.companion.Connection",self.game.connect))
            stack.enter_context(patch("ix.screen.read_window",self.game.window))
            stack.enter_context(patch.object(Profile,"read",return_value=Profile(
                {"forward":"q","jump":"space"},.5,(1,1),True,"wayland",28.,15.,70.)))
            stack.enter_context(patch("ix.desktop.notify"))
            for path in ("ix.luna.Perception.ask","ix.luna.api_key","ix.voice.microphone",
                         "ix.__main__.command_bar","ix.__main__.resume","ix.__main__.notify"):
                stack.enter_context(patch(path,side_effect=AssertionError("Unexpected external operation")))
            self.thread.start()
            self.stack = stack.pop_all()
        return self

    def arm(self):
        wait_for(self.game.ready.is_set)
        self.game.local_arm()
        wait_for(lambda: self.phone.status()["armed"])

    def result(self, action, timeout=4):
        identity = self.phone.press(action)
        def terminal():
            last = self.phone.status()["last"]
            if last and last["id"]==identity and last["state"] in {"done","failed","stopped","expired"}:
                return last
        return wait_for(terminal,timeout)

    def join(self):
        self.thread.join(4)
        assert not self.thread.is_alive()
        if self.error:
            raise self.error

    def __exit__(self,*_):
        try:
            if self.thread.is_alive():
                self.game.interrupt("stopped")
            self.join()
        finally:
            self.stack.close()
