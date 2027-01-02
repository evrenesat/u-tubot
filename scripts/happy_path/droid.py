"""A small adb + uiautomator driver: read the screen as text, move the D-pad focus onto a node, press OK, wait for a visible result."""
import os
import re
import subprocess
import threading
import time
import xml.etree.ElementTree as ET

SERIAL = os.environ.get("HP_SERIAL", "emulator-5554")
SHOTS = os.environ.get("HP_SHOTS", ".")
PKG = "dev.utubot.tv"
BOUNDS = re.compile(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]")
KEYS = {"up": "KEYCODE_DPAD_UP", "down": "KEYCODE_DPAD_DOWN", "left": "KEYCODE_DPAD_LEFT", "right": "KEYCODE_DPAD_RIGHT"}
TOAST_LISTEN_S = 4  # `uiautomator events` needs this long to start on a loaded emulator
TOAST_QUIET_S = 6  # a long message stays 3.5 s; this long after the last one no message window is closing any more


class StepFailed(Exception):
    pass


def adb_env():
    return dict(os.environ, HOME=os.environ.get("HP_ADB_HOME") or os.path.expanduser("~"))


def adb(*args, timeout=30, check=False):
    r = subprocess.run(["adb", "-s", SERIAL, *args], capture_output=True, timeout=timeout, env=adb_env())
    if check and r.returncode:
        raise StepFailed("adb %s failed: %s" % (" ".join(args), r.stderr.decode(errors="replace")[:300]))
    return r.stdout


def shell(cmd, **kw):
    return adb("shell", cmd, **kw).decode(errors="replace")


class Node:
    def __init__(self, el):
        self.text = el.get("text", "")
        self.desc = el.get("content-desc", "")
        self.rid = el.get("resource-id", "")
        self.cls = el.get("class", "")
        self.pkg = el.get("package", "")
        self.focused = el.get("focused") == "true"
        self.selected = el.get("selected") == "true"
        self.clickable = el.get("clickable") == "true"
        m = BOUNDS.match(el.get("bounds", ""))
        self.l, self.t, self.r, self.b = (int(x) for x in m.groups()) if m else (0, 0, 0, 0)

    @property
    def cx(self):
        return (self.l + self.r) // 2

    @property
    def cy(self):
        return (self.t + self.b) // 2

    def label(self):
        return self.text or self.desc

    def __repr__(self):
        return "<%s %r f=%s @%d,%d>" % (self.cls.rsplit(".", 1)[-1], self.label()[:40], self.focused, self.cx, self.cy)


dump_error = ""  # what uiautomator said the last time it could not read the screen


def dump(retries=5):
    """All nodes of the screen; uiautomator fails while the screen is busy, so it is tried again. The file is removed first and the
    dump's own success gates the cat: a dump that fails must never be answered with the previous screen's file, which reads as the
    screen it replaced (a player screen that never goes idle then looks like the page behind it).

    The dump is the plain one, not `--compressed`: on the emulator of the sync walk the compressed dump never answered on the
    player screen, playing or paused, while the plain one did (and every other screen answers both)."""
    global dump_error
    for _ in range(retries):
        out = shell("rm -f /sdcard/hp.xml; uiautomator dump /sdcard/hp.xml >/sdcard/hp.out 2>&1 && cat /sdcard/hp.xml || cat /sdcard/hp.out", timeout=40)
        i = out.find("<?xml")
        if i >= 0:
            try:
                return [Node(e) for e in ET.fromstring(out[i:]).iter("node")]
            except ET.ParseError:
                pass
        dump_error = " ".join(out.split())[:160] or "no answer"
        time.sleep(0.7)
    return []


def screenshot(name):
    path = os.path.join(SHOTS, name + ".png")
    with open(path, "wb") as f:
        f.write(adb("exec-out", "screencap", "-p", timeout=30))
    return path


def key(*names, pause=0.5):
    for n in names:
        adb("shell", "input", "keyevent", KEYS.get(n, n))
        time.sleep(pause)


def tap(x, y, pause=0.4):
    adb("shell", "input", "tap", str(int(x)), str(int(y)))
    if pause:
        time.sleep(pause)


def tap_node(node, pause=0.4):
    tap(node.cx, node.cy, pause)


def swipe(x1, y1, x2, y2, duration_ms=300, pause=0.4):
    adb("shell", "input", "swipe", str(int(x1)), str(int(y1)), str(int(x2)), str(int(y2)), str(int(duration_ms)))
    if pause:
        time.sleep(pause)


def screen_size():
    nodes = dump(retries=1)
    if nodes and nodes[0].r > 0 and nodes[0].b > 0:
        return nodes[0].r, nodes[0].b
    out = shell("wm size")
    sizes = re.findall(r"(\d+)x(\d+)", out)
    if sizes:
        return int(sizes[-1][0]), int(sizes[-1][1])
    return 1920, 1200


def screen_density():
    """The density the app is drawn at: the override `wm density` when one is set (the tablet profile's 240 dpi),
    else the physical density. The emulator's physical density differs from its configured `hw.lcd.density`; the
    override is the profile the app sees."""
    out = shell("wm density")
    override = re.search(r"Override density:\s*(\d+)", out)
    if override:
        return int(override.group(1))
    physical = re.search(r"Physical density:\s*(\d+)", out)
    if physical:
        return int(physical.group(1))
    any_density = re.search(r"(\d+)", out)
    if any_density:
        return int(any_density.group(1))
    raise StepFailed("could not read the display density from wm density: %r" % out.strip())


def touch_back(pause=1.5):
    width, height = screen_size()
    swipe(5, height // 2, width // 2, height // 2, 300, pause)


class ToastListener:
    """The toasts the device announces, read from `uiautomator events` while it runs."""

    def __init__(self):
        self.events = subprocess.Popen(["adb", "-s", SERIAL, "shell", "uiautomator", "events"], stdout=subprocess.PIPE,
                                       stderr=subprocess.STDOUT, text=True, errors="replace", env=adb_env())
        self.toasts, self.last, self.news = [], 0.0, threading.Condition()
        threading.Thread(target=self.read, daemon=True).start()

    def read(self):
        for line in self.events.stdout:
            if "TYPE_NOTIFICATION_STATE_CHANGED" in line:
                said = re.search(r"Text: \[(.*?)\]; ", line)
                with self.news:
                    self.toasts.append(said.group(1) if said else line.strip())
                    self.last = time.time()
                    self.news.notify_all()

    def wait(self, text, timeout):
        with self.news:
            return self.news.wait_for(lambda: any(text.lower() in toast.lower() for toast in self.toasts), timeout)

    def stop(self):
        """Ends the listener once no toast is on the screen, and before anything else is pressed: Android crashes the owner of
        a window that is closing at that moment (a null view in ViewRootImpl.getAccessibilityFocusedRect). A toast takes
        SystemUI with it, which leaves the screen black; a page takes the app."""
        while (left := self.last + TOAST_QUIET_S - time.time()) > 0:
            time.sleep(left)
        self.events.kill()
        shell("pkill -f '[u]iautomator events'")


def toast_after(press, text, timeout, while_shown=None):
    """Calls `press` and waits for a toast that holds `text`; returns the seconds it took, once the screen is quiet again.

    A toast is in no `uiautomator dump`, and over a playing film a dump takes many seconds or never answers. The device
    announces every toast with its text as an accessibility event, so those events are read instead. They are on before
    the press: a job that ends at once is not missed. `while_shown` is called with the toast on the screen."""
    listener = ToastListener()

    try:
        time.sleep(TOAST_LISTEN_S)
        start = time.time()
        press()
        if not listener.wait(text, timeout):
            raise StepFailed("no message %r within %d s; the messages shown: %s" % (text, timeout, listener.toasts))
        took = time.time() - start
        if while_shown:
            while_shown()
        return took
    finally:
        listener.stop()


def has_text(nodes, text, exact=False):
    return [n for n in nodes if (n.label() == text if exact else text.lower() in n.label().lower())]


def wait_for(what, pred, timeout=20, poll=0.6):
    """Poll the screen until pred(nodes) is truthy; the result is returned with the seconds it took."""
    start = time.time()
    last = []
    while time.time() - start < timeout:
        last = dump()
        found = pred(last)
        if found:
            return found, time.time() - start
        time.sleep(poll)
    texts = sorted({n.label() for n in last if n.label()})[:25]
    raise StepFailed("did not see %s within %d s; on screen: %s" % (what, timeout, texts))


def focus(match, what, max_presses=60):
    """Press the D-pad until the node chosen by `match(nodes)` has the focus; returns that node."""
    nodes = dump()
    for _ in range(max_presses):
        target = match(nodes)
        if not target:
            raise StepFailed("%s is not on the screen" % what)
        target = target[0] if isinstance(target, list) else target
        cur = [n for n in nodes if n.focused and n is not target and (n.l, n.t, n.r, n.b) != (target.l, target.t, target.r, target.b)]
        inside = [n for n in nodes if n.focused and n.l >= target.l - 4 and n.r <= target.r + 4 and n.t >= target.t - 4 and n.b <= target.b + 4]
        if inside or (target.focused):
            return target
        if not cur:
            key("down")
            nodes = dump()
            continue
        c = cur[-1]
        dx, dy = target.cx - c.cx, target.cy - c.cy
        key(("right" if dx > 0 else "left") if abs(dx) > abs(dy) else ("down" if dy > 0 else "up"), pause=0.35)
        nodes = dump()
    raise StepFailed("could not move the focus onto %s" % what)


def focus_node(match, what, max_presses=40, in_menu=False):
    """Press the D-pad until a focused node contains the centre of the node chosen by `match(nodes)`; returns that node.

    `in_menu` is for a list of rows: Left closes such a menu, so only Up and Down are pressed, and a screen read before
    the menu has put its focus on a row is read again instead of answered with a key."""
    nodes = dump()
    for _ in range(max_presses):
        found = match(nodes)
        for _ in range(4):
            if found:
                break
            time.sleep(1.0)
            nodes = dump()
            found = match(nodes)
        if not found:
            raise StepFailed("%s is not on the screen (top: %s)" % (what, top_activity()))
        target = found[0] if isinstance(found, list) else found
        focused = [n for n in nodes if n.focused and n.l <= target.cx <= n.r and n.t <= target.cy <= n.b]
        if focused:
            return target
        cur = [n for n in nodes if n.focused]
        if in_menu and not [n for n in cur if abs(n.cy - target.cy) >= target.b - target.t]:
            time.sleep(0.5)
            nodes = dump()
            continue
        if not cur:
            key("down")
            nodes = dump()
            continue
        c = min(cur, key=lambda n: (n.r - n.l) * (n.b - n.t))
        dx, dy = target.cx - c.cx, target.cy - c.cy
        key(("right" if dx > 0 else "left") if abs(dx) > abs(dy) and not in_menu else ("down" if dy > 0 else "up"), pause=0.45)
        nodes = dump()
    raise StepFailed("could not move the focus onto %s" % what)


def top_activity():
    out = shell("dumpsys activity activities | grep -m1 topResumedActivity")
    m = re.search(r"dev\.utubot\.tv/([\w.$]+)", out)
    return m.group(1).rsplit(".", 1)[-1] if m else out.strip()[:80]


def wait_activity(name, timeout=20):
    start = time.time()
    while time.time() - start < timeout:
        if name in top_activity():
            return time.time() - start
        time.sleep(0.4)
    raise StepFailed("the %s screen did not open within %d s (top: %s)" % (name, timeout, top_activity()))


def playback_state(pkg=PKG):
    """The app's media-session playback state, the line dumpsys prints for it; "" while the session is not up yet."""
    return shell("dumpsys media_session | grep -A12 'package=%s' | grep -m1 PlaybackState" % pkg).strip()


def wait_playing(what, timeout=20, settle=1.0, poll=0.5):
    """The player's media session shows a playing state that lasts `settle` seconds, or the step fails.

    The first play of a release whose subtitle is not on the TV fetches the subtitle while the film plays and
    re-opens the source once for it (UTB-1247, UTB-1654): the start passes through a brief playing state before
    that re-open drops the buffer and reaches a steady one seconds in, so the state is waited for and not sampled
    once at a fixed moment (UTB-1936). A player that never plays still fails, at `timeout`.
    """
    deadline = time.time() + timeout
    state = ""

    while time.time() < deadline:
        state = playback_state()

        if "PLAYING" in state:
            time.sleep(settle)
            state = playback_state()

            if "PLAYING" in state:
                return state

        time.sleep(poll)

    raise StepFailed("%s: the player is not playing (%s)" % (what, state[:120]))


def frames_advance(seconds=3.0, name="frames"):
    """Two screenshots `seconds` apart must differ: the test film moves a colour band and counts seconds."""
    from PIL import Image, ImageChops
    a = Image.open(screenshot(name + "-a")).convert("RGB")
    time.sleep(seconds)
    b = Image.open(screenshot(name + "-b")).convert("RGB")
    diff = ImageChops.difference(a, b).getbbox()
    return diff is not None
