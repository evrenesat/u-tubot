#!/usr/bin/env python3
"""The happy-path steps. Started by scripts/happy_path.sh once the stubs and the emulator are up (see there for the environment).

Each step asserts something visible: text found by uiautomator, an activity on top, frames that move. On a failure the step saves a
screenshot and the screen's texts under the run directory and the suite goes on to nothing else that depends on it (the steps share one
app session, so the first failure ends the run; later steps are reported as skipped). Exit 0 and a pass file only when every step passed.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import traceback
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

RUN = os.environ["HP_RUN"]
os.environ["HP_SHOTS"] = os.path.join(RUN, "shots")
import droid  # noqa: E402
from droid import StepFailed, dump, focus_node, has_text, key, screen_size, shell, swipe, tap, tap_node, touch_back, wait_for  # noqa: E402

REPO = os.environ["HP_REPO"]
APK = os.environ["HP_APK"]
RESULTS = os.environ["HP_RESULTS"]
FILMS = os.environ["HP_FILMS"]
BACKEND = os.environ["HP_BACKEND"]
ONLY = {s for s in os.environ.get("HP_ONLY", "").split(",") if s}
TOUCH = os.environ.get("HP_TOUCH") == "1"
PKG = droid.PKG
HOME_ACTIVITY = "com.liskovsoft.smartyoutubetv2.tv.launchers.HomeLauncherActivity"
HARNESS_ACTIVITY = "com.liskovsoft.smartyoutubetv2.tv.utubot.harness.CaptionsHarnessActivity"
BRIEFING_HARNESS = "com.liskovsoft.smartyoutubetv2.tv.utubot.harness.BriefingHarnessActivity"
BRIEFING_ACTIVITY = "com.liskovsoft.smartyoutubetv2.tv.utubot.UtubotBriefingActivity"
DETAILS_BUDGET_S = 2.0
PLAYER_START_S = 30
CUT_BUILD_S = 90
FILM_TITLE = "Paper Moons"
FILM_ID = "tt0000003"
# The sync step plays a film of its own: it leaves a resume point behind, and the cut step starts its film at the beginning (UTB-3237)
SYNC_FILM_TITLE = "Night Harbour"
SHELVES_DOWN_MAX = 5
SHELVES_UP_MAX = 4
SHELF_FILL_S = 8
PREFS = """<?xml version='1.0' encoding='utf-8' standalone='yes' ?>
<map>
    <string name="url">http://10.0.2.2:%(backend)s</string>
    <string name="token">happy-path-token</string>
    <boolean name="pair_prompt_done" value="true" />
    <boolean name="setup_prompt_done" value="true" />
    <boolean name="films_developer" value="true" />
    <string name="films_catalog_url">http://10.0.2.2:%(films)s</string>
    <string name="films_addon_url">http://10.0.2.2:%(films)s</string>
    <string name="films_rd_token">tok</string>
    <string name="search_fixture_url">http://10.0.2.2:%(films)s</string>
</map>
"""


T0 = time.time()


def log(msg):
    print("  [%3.0f s] %s" % (time.time() - T0, msg), flush=True)


def text_of(nodes, rid_part):
    return [n for n in nodes if rid_part in n.rid]


def row_nodes(nodes, title):
    """The title node of a menu row and its summary line under it."""
    t = [n for n in nodes if n.rid.endswith("/title") and n.text.startswith(title)]
    if not t:
        return None, None
    t = t[0]
    s = [n for n in nodes if n.rid.endswith("/summary") and 0 < n.t - t.b < 20 and n.l == t.l]
    return t, (s[0] if s else None)


def rail_frames(nodes):
    return sorted([n for n in nodes if n.clickable and n.cls.endswith("FrameLayout") and n.l <= 50 and n.r - n.l <= 220],
                  key=lambda n: n.t)


def dismiss_account_picker():
    if not TOUCH:
        return
    for _ in range(3):
        nodes = dump()
        guests = [n for n in nodes if n.rid.endswith("modern_picker_guest")]
        if not guests:
            return
        tap_node(guests[0], pause=0.5)
    raise StepFailed("the account picker did not close")


def touch_scroll_rail_to_bottom():
    width, height = screen_size()
    x = min(84, width // 4)
    for _ in range(4):
        swipe(x, int(height * 0.78), x, int(height * 0.22), 300, pause=0.4)


def touch_activate(match, what):
    nodes = dump()
    found = match(nodes)
    if not found:
        raise StepFailed("%s is not on the screen (top: %s)" % (what, droid.top_activity()))
    target = found[0] if isinstance(found, list) else found
    focused = [n for n in nodes if n.focused and n.l <= target.cx <= n.r and n.t <= target.cy <= n.b]
    if focused:
        clicked = time.time()
        tap_node(target, pause=0.7)
        return clicked
    started = time.time()
    tap_node(target, pause=0.5)
    nodes = dump()
    found = match(nodes)
    if found:
        clicked = time.time()
        tap_node(found[0], pause=0.7)
        return clicked
    return started


def touch_rail_open(name):
    dismiss_account_picker()
    touch_scroll_rail_to_bottom()
    if name == "Films":
        pred = lambda ns: [x for x in ns if x.rid.endswith("modern_shelf_title") and x.text.startswith("Library:")]
    else:
        pred = lambda ns: has_text(ns, "AI features") or has_text(ns, "Updates") or has_text(ns, "General")
    for _ in range(3):
        nodes = dump()
        labels = rail_item(name)(nodes)
        frames = rail_frames(nodes)
        if labels:
            target = labels[0]
        elif len(frames) >= 2:
            target = frames[-2] if name == "Films" else frames[-1]
        else:
            touch_scroll_rail_to_bottom()
            frames = rail_frames(dump())
            if len(frames) < 2:
                raise StepFailed("the rail has no %s entry" % name)
            target = frames[-2] if name == "Films" else frames[-1]
        tap_node(target, pause=0.8)
        start = time.time()
        while time.time() - start < 3:
            nodes = dump()
            if pred(nodes):
                return nodes, time.time() - start
            time.sleep(0.4)
    raise StepFailed("touch did not open %s from the rail (top: %s)" % (name, droid.top_activity()))


def install_and_start():
    droid.adb("install", "-r", APK, check=True, timeout=180)
    shell("pm grant %s android.permission.POST_NOTIFICATIONS" % PKG)
    prefs = PREFS % {"backend": BACKEND, "films": FILMS}
    p = subprocess.run(["adb", "-s", droid.SERIAL, "shell", "run-as %s sh -c 'mkdir -p shared_prefs; cat > shared_prefs/utubot_settings.xml'" % PKG],
                       input=prefs.encode(), capture_output=True, env=dict(os.environ, HOME=os.environ["HP_ADB_HOME"]))
    if p.returncode:
        raise StepFailed("could not write the app's settings: %s" % p.stderr.decode()[:200])
    shell("am force-stop " + PKG)
    shell("am start -n %s/%s" % (PKG, HOME_ACTIVITY))


def seed_film_progress(title_id, position_ms, duration_ms):
    """Put a film's watch position in the app's progress store and queue it for the server: the next open resumes there and the
    Continue watching row shows it even while the server's copy is fresh (the suite's cut drops that second)."""
    shell("am force-stop " + PKG)
    now = int(time.time() * 1000)
    entry = json.dumps({"type": "movie", "titleId": title_id, "name": FILM_TITLE, "poster": "", "season": 0, "episode": 0,
                        "position": position_ms, "duration": duration_ms, "updated": now, "device": "", "removed": False},
                       separators=(",", ":"))
    prefs = "<?xml version='1.0' encoding='utf-8' standalone='yes' ?>\n<map>\n    <string name=\"%s\">%s</string>\n</map>\n" % (
        title_id, entry)
    sync = ("<?xml version='1.0' encoding='utf-8' standalone='yes' ?>\n<map>\n    <string name=\"pending\">%s</string>\n"
            "    <long name=\"seq\" value=\"0\" />\n    <boolean name=\"dismissals_migrated\" value=\"true\" />\n</map>\n"
            % json.dumps([title_id]))
    base = "<?xml version='1.0' encoding='utf-8' standalone='yes' ?>\n<map>\n</map>\n"
    for name, content in (("utubot_films_progress.xml", prefs), ("utubot_films_progress_sync.xml", sync),
                          ("utubot_films_progress_base.xml", base)):
        p = subprocess.run(["adb", "-s", droid.SERIAL, "shell",
                            "run-as %s sh -c 'mkdir -p shared_prefs; cat > shared_prefs/%s'" % (PKG, name)],
                           input=content.encode(), capture_output=True, env=dict(os.environ, HOME=os.environ["HP_ADB_HOME"]))
        if p.returncode:
            raise StepFailed("could not write %s: %s" % (name, p.stderr.decode()[:200]))
    shell("am start -n %s/%s" % (PKG, HOME_ACTIVITY))
    wait_for("the main screen after the progress seed", lambda n: text_of(n, "modern_top_bar_search"), timeout=60)


def sidebar_open():
    """Open the left rail: Left from wherever the focus is until the rail's labels show."""
    for _ in range(6):
        if text_of(dump(), "modern_rail_label"):
            return
        key("left", pause=0.8)
    raise StepFailed("the left rail did not open")


def rail_item(name):
    return lambda nodes: [n for n in nodes if n.rid.endswith("modern_rail_label") and n.text == name]


def rail_focus(name):
    """The rail is one column: Down or Up until the focused row holds the item's label."""
    sidebar_open()
    key(*["down"] * 24, pause=0.15)  # to the end of the rail; the check below puts the focus right when the end is another item
    for _ in range(40):
        nodes = dump()
        target = rail_item(name)(nodes)
        focused = [n for n in nodes if n.focused and n.l < 100 and (n.r - n.l) > 300]
        if target and focused and focused[0].t <= target[0].cy <= focused[0].b:
            return target[0]
        if target and focused:
            key("down" if target[0].cy > focused[0].cy else "up", pause=0.5)
        else:
            key("down", pause=0.5)
    raise StepFailed("could not put the focus on the %s item of the rail" % name)


def go_to_films():
    if TOUCH:
        nodes = dump()
        if [x for x in nodes if x.rid.endswith("modern_shelf_title") and x.text.startswith("Library:")]:
            return nodes
        return touch_rail_open("Films")[0]
    rail_focus("Films")
    key("right", pause=1.0)
    nodes, _ = wait_for("the Films rows", lambda n: [x for x in n if x.rid.endswith("modern_shelf_title") and x.text not in ("Search",)]
                        or None, timeout=25)
    return nodes


# ---------------------------------------------------------------- steps

def step_1_start():
    """The app starts and shows the main screen: top bar, clock and the rail with the Films entry."""
    install_and_start()
    nodes, took = wait_for("the main screen", lambda n: text_of(n, "modern_top_bar_search") and text_of(n, "modern_top_bar_clock"), timeout=60)
    log("main screen after %.1f s" % took)
    if "ModernBrowseActivity" not in droid.top_activity():
        raise StepFailed("the main screen is not the activity on top: %s" % droid.top_activity())
    if TOUCH:
        dismiss_account_picker()
        nodes, took = touch_rail_open("Films")
        log("the Films rail entry opened its rows by touch after %.1f s" % took)
    else:
        sidebar_open()
        nodes = dump()
        missing = [n for n in ("YouTube home", "Shorts", "Music") if not has_text(nodes, n, exact=True)]
        if missing:
            raise StepFailed("the rail lacks %s" % missing)
        key("right", pause=0.5)


def step_2_film_details():
    """Films: the posters show; OK on a film card opens its details page with the title, the scores and the streams within 2 s."""
    go_to_films()
    nodes = dump()
    cards = [n for n in nodes if n.rid.endswith("modern_card_title") and n.text == FILM_TITLE]
    if not cards:
        raise StepFailed("no %s card in the Films rows" % FILM_TITLE)
    card_match = lambda ns: [n for n in ns if n.rid.endswith("modern_card_title") and n.text == FILM_TITLE][:1]
    if TOUCH:
        pressed = touch_activate(card_match, "the %s card" % FILM_TITLE)
    else:
        focus_node(card_match, "the %s card" % FILM_TITLE)
        pressed = time.time()
        key("DPAD_CENTER", pause=0)
    deadline_ok = []

    def details(n):
        if has_text(n, FILM_TITLE, exact=True) and any(x.text.endswith(" GB") for x in n) and has_text(n, "Streams", exact=True):
            return n
        return None

    start = time.time()
    seen = None
    while time.time() - pressed < 15:
        asked = time.time() - pressed
        n = dump()
        seen = details(n)
        if seen:
            deadline_ok.append(asked)
            break
        time.sleep(0.2)
    if not seen:
        raise StepFailed("the details page of %s did not show its title and streams (top: %s)" % (FILM_TITLE, droid.top_activity()))
    log("details asked for after %.1f s, complete" % deadline_ok[0])
    if deadline_ok[0] > DETAILS_BUDGET_S:
        raise StepFailed("the details page took %.1f s to show title and streams (budget %.1f s)" % (deadline_ok[0], DETAILS_BUDGET_S))
    if "FilmDetailsActivity" not in droid.top_activity():
        raise StepFailed("the details screen is not on top")
    # the scores of the title: the IMDb one on the facts line, the Rotten Tomatoes ones as chips (fixtures.SCORES)
    wait_for("the scores of %s" % FILM_TITLE, lambda n: [x for x in n if x.text == "RT 92%"] or None, timeout=15)
    nodes = dump()
    if not any("IMDb 7.9" in x.text for x in nodes):
        raise StepFailed("the facts line of %s carries no IMDb score: %s" % (FILM_TITLE, [x.text for x in nodes][:14]))
    if not any(x.text == "audience 85%" for x in nodes):
        raise StepFailed("the details page of %s shows no audience score: %s" % (FILM_TITLE, [x.text for x in nodes][:14]))
    log("the scores of %s are on the details page" % FILM_TITLE)


def back_to(activity, presses=5):
    """Back until `activity` is on top (the first Back in a player may only hide its controls)."""
    for _ in range(presses):
        if activity in droid.top_activity():
            time.sleep(1.0)
            return
        if TOUCH:
            touch_back(pause=1.8)
        else:
            key("BACK", pause=1.8)
    if activity not in droid.top_activity():
        raise StepFailed("Back did not lead to %s (top: %s)" % (activity, droid.top_activity()))


def back_once(activity, what):
    """One Back press and nothing else must land on `activity`: the details screen carries the screen that opened it and goes back
    there itself, as it was (UTB-1258). A Back left to the system ended the app on the owner's TV."""
    if TOUCH:
        touch_back(pause=0)
    else:
        key("BACK", pause=0)

    try:
        took = droid.wait_activity(activity, 10)
    except StepFailed:
        droid.screenshot("back-from-" + what.replace(" ", "-"))
        raise StepFailed("one Back from %s did not land on %s (top: %s)" % (what, activity, droid.top_activity()))

    log("Back from %s: %s after %.1f s" % (what, activity, took))


def player_up(what):
    droid_wait = droid.wait_activity("ModernPlaybackActivity", PLAYER_START_S)
    log("%s: player after %.1f s" % (what, droid_wait))
    # The picture runs is what this asserts, not how fast the player gets there: the first play of a release whose
    # subtitle is not on the TV re-opens its source once for the subtitle it fetches while it plays (UTB-1654), so
    # the playing state is waited for, not sampled at a fixed moment (UTB-1936).
    droid.wait_playing(what)
    if not droid.frames_advance(3.0, "frames-" + what.replace(" ", "-")):
        raise StepFailed("%s: the picture did not change in 3 s" % what)


def step_3_play():
    """Play: the player opens and the picture runs; Back from the player is the details page, one Back from it the screen it came from."""
    if TOUCH:
        touch_activate(lambda ns: [n for n in ns if n.text.startswith("▶")][:1], "the Play button")
    else:
        key("DPAD_CENTER", pause=0)
    player_up("film")
    if TOUCH:
        deadline = time.time() + 15
        while droid.top_activity() != "ModernPlaybackActivity" and time.time() < deadline:
            time.sleep(0.5)
        if droid.top_activity() != "ModernPlaybackActivity":
            raise StepFailed("the player screen is not clear (top: %s)" % droid.top_activity())
    back_to("FilmDetailsActivity")
    back_once("ModernBrowseActivity", "the film details page")  # UTB-1258: the next step opens the film afresh, as a viewer would
    wait_for("the Films rows again", lambda n: [x for x in n if x.rid.endswith("modern_card_title")], timeout=15)


# The subtitle-sync step of the suite (checkpoint b4): the sync job's window step is the suite's own fixture
# (fixtures.sync_listener), which hears the add-on's subtitle 2.4 s early, so the server answers a shift and the TV moves
# every cue 2.4 s later while the film plays. The line below is the end of that answer; the plan file for run 15 is not on
# disk, so the TV's own toast is what is waited for here (a4 names it "Subtitles synced." after the server's line).
SYNC_MOVE_LINE = "2.4 s later"
SYNC_UNDO_LINE = "Sync undone."


# The bar's keys that open the Subtitles dialog, in the order the modern skin holds its buttons (INFO shows the bar, two
# rights reach Subtitles); the rest are the other orders a skin may use. The bar itself is never read (open_subtitles).
SUBTITLE_REQUEST_ROW = "Request subtitles"
DIALOG_READS = 6
SUBTITLE_DIALOG_KEYS = (("right", "right"), ("right",), ("down", "right"), ("right", "down"),
                        ("down", "down", "right"), ("up", "right"), ("left", "right"), ())


def open_subtitles():
    """The player's Subtitles dialog; returns the texts of its rows, top to bottom, the focused first row included.

    The bar is not read by the tree: over a playing film `uiautomator dump` waits for an idle screen that never comes.
    The bar is opened by its keys instead and the press is verified by what the dialog itself lists, so a skin that
    orders its buttons differently still lands on it."""
    for moves in SUBTITLE_DIALOG_KEYS:
        key("KEYCODE_INFO", pause=1.5)
        for move in moves:
            key(move, pause=0.5)
        key("DPAD_CENTER", pause=2.5)
        texts = [n.text for n in dump(retries=2) if n.text]
        in_dialog = droid.top_activity() == "ModernDialogActivity"
        if in_dialog and SUBTITLE_REQUEST_ROW not in texts:
            # A dialog is open and the reader gave nothing or half of it (a busy machine). Closing it here would throw away the
            # right one, and the bar's INFO key toggles, so the next tries would start from another state: read once more instead.
            texts = [n.text for n in dump(retries=DIALOG_READS) if n.text]
        if SUBTITLE_REQUEST_ROW in texts:
            return texts
        log("keys %s: %s" % ("+".join(moves) or "none", "a dialog with %s" % (texts[:4] or "no readable text (%s)" % droid.dump_error) if in_dialog else "no dialog"))
        if in_dialog:
            key("KEYCODE_BACK", pause=1.2)
    raise StepFailed("the player's Subtitles dialog did not open (the bar's keys tried: %s)" % (SUBTITLE_DIALOG_KEYS,))


def move_to_row(texts, row):
    """The focus on the dialog's button `row`, counted down from "Request subtitles", the row under the focused one.

    No screen is read between the presses: each read takes seconds over a playing film, and the film ends meanwhile."""
    for _ in range(1 + texts.index(row) - texts.index(SUBTITLE_REQUEST_ROW)):
        key("down", pause=0.6)


def sync_row(starts_with):
    """The Subtitles dialog open with the focus on its sync button. The button is there only while a subtitle from the
    internet is in use; the film starts with the best one, and the picker's first one is taken when it did not."""
    texts = open_subtitles()
    row = next((text for text in texts if text.startswith(starts_with)), None)
    log("the Subtitles dialog, looking for %r: %s" % (starts_with, texts))
    if row is None:
        droid.screenshot("no-%s-row" % starts_with.lower().replace(" ", "-"))
        focus_node(lambda ns: [x for x in ns if x.text.startswith("From the internet")][:1], "the best internet subtitle")
        key("DPAD_CENTER", pause=2)
        texts = open_subtitles()
        row = next((text for text in texts if text.startswith(starts_with)), None)
    if row is None:
        raise StepFailed("the Subtitles dialog has no %r button: %s" % (starts_with, texts))
    move_to_row(texts, row)


def touch_player_button(label, what):
    """Tap the middle of the player to show its controls, then tap the Subtitles button by its place in the modern controls row."""
    if label != "Subtitles":
        raise StepFailed("%s is not a player button this touch helper knows" % what)

    width, height = screen_size()
    # The film player opens with a ready-cut offer dialog over it (the cut is offered for 8 s when the film has one ready):
    # wait until it is gone so the tap below reaches the player.
    deadline = time.time() + 15
    while droid.top_activity() != "ModernPlaybackActivity" and time.time() < deadline:
        time.sleep(0.5)

    if droid.top_activity() != "ModernPlaybackActivity":
        raise StepFailed("%s: the player screen is not clear (top: %s)" % (what, droid.top_activity()))

    tap(width // 2, height // 2, pause=1.2)  # show the controls overlay
    # Modern control bar, in dp: the end pill holds ten compact 30 dp buttons from a 48 dp end margin, Subtitles second from
    # its left; the dock's centre is 448.5 - 30 - 48/2 dp below the row's top, which is the screen's top (ModernVideoPlayerGlue
    # aligns the row at 0). Read the density the app is drawn at instead of assuming the emulator's physical one.
    density = droid.screen_density()
    px_per_dp = density / 160.0
    x = width - int((48 + (10 - 1.5) * 30) * px_per_dp + 0.5)
    y = int((448.5 - 30 - 48 / 2) * px_per_dp + 0.5)
    log("%s tap at (%d, %d) from wm density %d dpi" % (label, x, y, density))
    tap(x, y, pause=1.5)


def touch_open_subtitles():
    touch_player_button("Subtitles", "the Subtitles button")
    nodes, took = wait_for("the Subtitles dialog", lambda n: n if (
        has_text(n, "Request subtitles", exact=True)
        or [x for x in n if x.text.startswith("Sync this subtitle") or x.text.startswith("Undo sync")]) else None, timeout=25)
    log("the Subtitles dialog opened by touch after %.1f s" % took)
    return nodes


def touch_close_dialog(pause=1.5):
    """Edge swipe closes a dialog; retry when the drag was swallowed (a toast or a busy screen can leave it open)."""
    for _ in range(3):
        touch_back(pause=pause)
        if "DialogActivity" not in droid.top_activity():
            return
        time.sleep(0.8)
    raise StepFailed("the dialog did not close by touch (top: %s)" % droid.top_activity())


def touch_subtitles_row(starts_with):
    """Tap the dialog's sync button. A film that started with no internet subtitle first takes its best one."""
    nodes = touch_open_subtitles()
    row = next((n for n in nodes if n.text.startswith(starts_with)), None)
    if row is None:
        internet = [n for n in nodes if n.text.startswith("From the internet")]
        if not internet:
            raise StepFailed("the Subtitles dialog has no %r button or internet subtitle: %s"
                             % (starts_with, sorted({n.text for n in nodes if n.text})))
        tap_node(internet[0], pause=2)
        touch_close_dialog(pause=1.5)  # the picker stays open after a pick; close it before opening it again
        nodes = touch_open_subtitles()
        row = next((n for n in nodes if n.text.startswith(starts_with)), None)
    if row is None:
        raise StepFailed("the Subtitles dialog has no %r button: %s" % (starts_with, sorted({n.text for n in nodes if n.text})))
    return row


def sync_step():
    """Play a film, sync its best internet subtitle while it plays, and take the sync back off."""
    card_match = lambda ns: [n for n in ns if n.rid.endswith("modern_card_title") and n.text == SYNC_FILM_TITLE][:1]
    if TOUCH:
        go_to_films()
        card_into_view(SYNC_FILM_TITLE)
        wait_for("the %s card" % SYNC_FILM_TITLE, card_match, timeout=15)
        touch_activate(card_match, "the %s card" % SYNC_FILM_TITLE)
    else:
        focus_node(card_match, "the %s card" % SYNC_FILM_TITLE)
        key("DPAD_CENTER", pause=0)
    wait_for("the details page", lambda n: has_text(n, "Streams", exact=True), timeout=15)
    if TOUCH:
        touch_activate(lambda ns: [n for n in ns if n.text.startswith("\u25b6")][:1], "the Play button")
    else:
        key("DPAD_CENTER", pause=0)  # the details page opens on its Play button: one press starts the film (as step 3 does)
    player_up("film for the sync")
    if TOUCH:
        row = touch_subtitles_row("Sync this subtitle")
        took = droid.toast_after(lambda: tap_node(row, pause=0), SYNC_MOVE_LINE, timeout=180)
        log("the sync landed after %.1f s" % took)
        touch_close_dialog(pause=1.5)  # out of the dialog; the message is gone, so only the film can change the picture
        droid.wait_playing("the film after the sync")
        if not droid.frames_advance(3.0, "frames-after-the-sync"):
            raise StepFailed("the picture stood still after the sync")
        log("the film kept playing")
        row = touch_subtitles_row("Undo sync")
        droid.toast_after(lambda: tap_node(row, pause=0), SYNC_UNDO_LINE, timeout=30)
        log("the sync is undone")
        touch_close_dialog(pause=1.5)
    else:
        sync_row("Sync this subtitle")
        took = droid.toast_after(lambda: key("DPAD_CENTER", pause=0), SYNC_MOVE_LINE, timeout=180)
        log("the sync landed after %.1f s" % took)
        key("KEYCODE_BACK", pause=1.5)  # out of the dialog; the message is gone, so only the film can change the picture
        droid.wait_playing("the film after the sync")
        if not droid.frames_advance(3.0, "frames-after-the-sync"):
            raise StepFailed("the picture stood still after the sync")
        log("the film kept playing")
        sync_row("Undo sync")
        droid.toast_after(lambda: key("DPAD_CENTER", pause=0), SYNC_UNDO_LINE, timeout=30)
        log("the sync is undone")
        key("BACK", pause=1.5)
    back_to("FilmDetailsActivity")
    back_once("ModernBrowseActivity", "the film details page")
    wait_for("the Films rows again", lambda n: [x for x in n if x.rid.endswith("modern_card_title")], timeout=15)


def wait_for_card_from_the_top(title):
    """The shelves fill one after the other, and one that comes late pushes the focus down past the card (2 Jan 2027). Give them time
    to fill; when the card is still not on the screen, put the focus at the top, so that going down passes every shelf."""
    deadline = time.time() + SHELF_FILL_S
    while time.time() < deadline:
        if [n for n in dump() if n.rid.endswith("modern_card_title") and n.text == title]:
            return
        time.sleep(0.5)
    log("%s is not on the screen after %d s: looking from the top" % (title, SHELF_FILL_S))
    for _ in range(SHELVES_UP_MAX):
        key("up")


def card_into_view(title):
    """Go down the shelves while the card's title is below the screen: a film left in "Continue watching" pushes the library shelf
    down. `focus_node` reads the screen again after this and fails the step when the card is still not there."""
    for _ in range(SHELVES_DOWN_MAX):
        if [n for n in dump() if n.rid.endswith("modern_card_title") and n.text == title]:
            return
        if TOUCH:
            width, height = screen_size()
            swipe(width // 2, int(height * 0.72), width // 2, int(height * 0.35), 300, pause=1.0)
        else:
            key("down", pause=1.0)


def step_4_cut():
    """Cuts: the film resumes at 1:00 inside a drop of the Highlights cut; the menu builds it, applies it and plays out of the drop."""
    seed_film_progress(FILM_ID, 60_000, 300_000)
    log("film progress seeded at 1:00")
    go_to_films()
    wait_for_card_from_the_top(FILM_TITLE)
    card_into_view(FILM_TITLE)
    card_match = lambda ns: [n for n in ns if n.rid.endswith("modern_card_title") and n.text == FILM_TITLE][:1]
    if TOUCH:
        wait_for("the %s card" % FILM_TITLE, card_match, timeout=15)
        touch_activate(card_match, "the %s card" % FILM_TITLE)
    else:
        focus_node(card_match, "the %s card" % FILM_TITLE)
        key("DPAD_CENTER", pause=0)
    wait_for("the details page", lambda n: has_text(n, "Streams", exact=True) and any(x.text.endswith(" GB") for x in n), timeout=15)
    log("looking for the Cuts button")
    if TOUCH:
        touch_activate(lambda ns: [n for n in ns if n.text.startswith("\u2702")][:1], "the Cuts button")
    else:
        details_button("\u2702")
        log("on the Cuts button")
        key("DPAD_CENTER", pause=0)
    wait_for("the stream chooser", lambda n: has_text(n, "Cuts for which stream?"), timeout=15)
    if TOUCH:
        touch_activate(lambda ns: [n for n in ns if "(Play uses this)" in n.label()][:1], "the stream Play uses")
    else:
        key("DPAD_CENTER", pause=0)
    nodes, took = wait_for("the Director's cut menu", lambda n: has_text(n, "Director's cut", exact=True) and row_nodes(n, "Highlights in 5 min")[0], timeout=20)
    log("cut menu after %.1f s" % took)
    highlights_match = lambda ns: [row_nodes(ns, "Highlights in 5 min")[0]] if row_nodes(ns, "Highlights in 5 min")[0] else []
    if TOUCH:
        touch_activate(highlights_match, "the Highlights row")
    else:
        focus_node(highlights_match, "the Highlights row", in_menu=True)
        key("DPAD_CENTER", pause=0)
    ready = re.compile(r"^\d+:\d\d of \d+:\d\d$")
    nodes, took = wait_for("the cut to be ready", lambda n: (row_nodes(n, "Highlights in 5 min")[1] is not None
                                                             and ready.match(row_nodes(n, "Highlights in 5 min")[1].text)), timeout=CUT_BUILD_S)
    nodes = dump()
    log("cut ready after %.1f s: %s" % (took, row_nodes(nodes, "Highlights in 5 min")[1].text))
    droid.screenshot("cut-ready")
    log("applying the ready cut")
    if TOUCH:
        touch_activate(lambda ns: [row_nodes(ns, "Highlights in 5 min")[0]] if row_nodes(ns, "Highlights in 5 min")[0] else [], "the ready Highlights row")
        time.sleep(1.5)
        back_to("FilmDetailsActivity")
    else:
        key("DPAD_CENTER", pause=1.5)
        key("BACK", pause=2)
        nodes = dump()
        if not has_text(nodes, FILM_TITLE, exact=True):
            key("BACK", pause=2)
    wait_for("the details page", lambda n: has_text(n, "Streams", exact=True), timeout=10)
    play_match = lambda ns: [n for n in ns if n.text.startswith("▶")][:1]
    if TOUCH:
        touch_activate(play_match, "the Play button")
    else:
        focus_node(play_match, "the Play button")
        key("DPAD_CENTER", pause=0)
    player_up("cut")
    # UTB-1252: the one-press cut on/off button is in the control bar while the cut plays. The player screen never goes idle for
    # uiautomator (its progress and elapsed-time views keep posting, "ERROR: could not get idle state" playing or paused), so the
    # bar is captured here and not asserted: the button's states are pinned by UtubotCutControllerTest's cutOnButton_* tests and
    # the captures go to the pull request (docs/screenshots/cuts).
    # KEYCODE_INFO toggles the bar: it is sent only when the dump does not show the bar already up, so the key cannot hide the
    # bar the capture is of (a dump that cannot read the busy player screen shows nothing, and the key goes as before)
    if TOUCH:
        width, height = screen_size()
        tap(width // 2, height // 2, pause=2)
    else:
        if not any(n.rid.endswith("control_bar") for n in dump()):
            key("KEYCODE_INFO", pause=2)
    droid.screenshot("cut-bar")
    log("the control bar over the playing cut is captured (the button's states are pinned by the unit tests)")
    if TOUCH:
        touch_back(pause=1.5)
    else:
        key("BACK", pause=1.5)
    back_to("FilmDetailsActivity")
    back_once("ModernBrowseActivity", "the film details page")


def details_button(prefix):
    """The buttons of the details page sit in the top row: Up to that row, then Left or Right until the focused one starts with prefix."""
    for _ in range(12):
        nodes = dump()
        buttons = sorted([n for n in nodes if n.text[:1] in ("\u25b6", "\u2702")], key=lambda n: n.l)
        want = [b for b in buttons if b.text.startswith(prefix)]
        if not want:
            raise StepFailed("no %s button on the details page" % prefix)
        w = want[0]
        if any(n.focused and n.l <= w.cx <= n.r and n.t <= w.cy <= n.b and (n.r - n.l) < 1000 for n in nodes):
            return w
        focused = [b for b in buttons if b.focused]
        if not focused:
            key("up", pause=0.5)
        else:
            key("right" if want[0].l > focused[0].l else "left", pause=0.6)
            if [n for n in dump() if n.focused and n.text.startswith(focused[0].text[:3])]:
                key("down", "up", pause=0.8)  # the key was not taken: the page has not got its input focus back yet
    raise StepFailed("could not focus the %s button; buttons: %s; focused: %s" % (prefix, buttons, [n for n in nodes if n.focused]))


IME_PKG = None


def ime_package():
    global IME_PKG
    if IME_PKG is None:
        IME_PKG = shell("settings get secure default_input_method").strip().split("/")[0]
    return IME_PKG


def keyboard_nodes(nodes):
    pkg = ime_package()
    if pkg:
        return [n for n in nodes if n.pkg == pkg]
    return [n for n in nodes if n.pkg and n.pkg != PKG]


def keyboard_key(nodes, ch):
    for n in keyboard_nodes(nodes):
        label = n.label().strip()
        if len(label) == 1 and label.lower() == ch.lower():
            return n
    return None


def keyboard_search_action(nodes):
    keys = keyboard_nodes(nodes)
    for n in keys:
        label = n.label().lower()
        if any(word in label for word in ("search", "enter", "go", "done")):
            return n
    if keys:
        bottom = max(n.b for n in keys)
        row = sorted([n for n in keys if n.b >= bottom - 20], key=lambda n: n.r)
        if row:
            return row[-1]
    return None


def touch_search_text(text):
    """Type the query on the tablet's on-screen keyboard and press its search action by touch."""
    nodes = dump()
    if not keyboard_nodes(nodes):
        field = text_of(nodes, "modern_search_field")[:1]
        if field:
            tap_node(field[0], pause=0.8)
    nodes, took = wait_for("the on-screen keyboard", lambda n: keyboard_nodes(n) or None, timeout=15)
    log("the on-screen keyboard opened after %.1f s" % took)
    keys = keyboard_nodes(nodes)
    letters = [n.label().strip() for n in keys if len(n.label().strip()) == 1 and n.label().strip().isalpha()]
    if letters and all(label.isupper() for label in letters):
        shift = next((n for n in keys if "shift" in n.label().lower()), None)
        if shift:
            tap_node(shift, pause=0.5)
            nodes = dump()
    for ch in text:
        node = keyboard_key(nodes, ch)
        if node is None:
            nodes = dump()
            node = keyboard_key(nodes, ch)
        if node is None:
            raise StepFailed("the on-screen keyboard has no %r key; keys: %s"
                             % (ch, sorted({n.label() for n in keyboard_nodes(nodes) if n.label()})))
        tap_node(node, pause=0.35)
    wait_for("the search field with %r" % text, lambda n: [x for x in text_of(n, "modern_search_field") if x.text == text], timeout=10)
    action = keyboard_search_action(dump())
    if action is None:
        raise StepFailed("the on-screen keyboard has no search action key; keys: %s"
                         % sorted({n.label() for n in keyboard_nodes(dump()) if n.label()}))
    tap_node(action, pause=0)


def search_for(text, films=False):
    """From the main screen (or the Films section): the top bar's Search, then the query and the search action (tapped on the on-screen keyboard in touch mode)."""
    shell("am start -n %s/%s" % (PKG, HOME_ACTIVITY))
    wait_for("the main screen", lambda n: text_of(n, "modern_top_bar_search"), timeout=20)
    if TOUCH:
        dismiss_account_picker()
        if films:
            go_to_films()
        touch_activate(lambda ns: text_of(ns, "modern_top_bar_search")[:1], "the search box")
    else:
        if films:
            go_to_films()
        focus_node(lambda ns: text_of(ns, "modern_top_bar_search")[:1], "the search box")
        key("DPAD_CENTER", pause=1.5)
    wait_for("the search field", lambda n: text_of(n, "modern_search_field"), timeout=15)
    if TOUCH:
        touch_search_text(text)
    else:
        shell("input text %s" % text)
        time.sleep(0.8)
        key("ENTER", pause=0)


def step_5_youtube():
    """A YouTube video opens from the search rows (YouTube's answer is the stub); the player of the app then plays the recorded demo video (cassette id `utubot_demo`, media from the archive served by the stub) and its position advances."""
    search_for("lofi")
    nodes, took = wait_for("the YouTube rows", lambda n: has_text(n, "Videos", exact=True) and [x for x in n if x.rid.endswith("modern_card_title")], timeout=30)
    log("YouTube rows after %.1f s" % took)
    card_match = lambda ns: [n for n in ns if n.rid.endswith("modern_card_title") and "lofi" in n.text.lower()][:1]
    if TOUCH:
        touch_activate(card_match, "a video card")
    else:
        focus_node(card_match, "a video card")
        key("DPAD_CENTER", pause=0)
    droid.wait_activity("ModernPlaybackActivity", 20)
    log("the video opened the player screen")
    if TOUCH:
        touch_back(pause=2)
    else:
        key("BACK", pause=2)
    droid.shell("am force-stop " + PKG)
    shell("am start -n %s/%s --es video_id utubot_demo --es url http://10.0.2.2:%s/media/film.mp4" % (PKG, HARNESS_ACTIVITY, FILMS))
    pos = re.compile(r"position (\d+) s")

    def position():
        found = [pos.search(n.text) for n in dump() if pos.search(n.text)]
        return int(found[0].group(1)) if found else None

    first, _ = wait_for("the harness position", lambda n: [pos.search(x.text) for x in n if pos.search(x.text)] or None, timeout=30)
    start = int(first[0].group(1))
    time.sleep(4)
    later = position()
    if later is None or later <= start:
        raise StepFailed("the player's position did not advance (%s -> %s)" % (start, later))
    log("the player went from %d s to %d s" % (start, later))
    shell("am force-stop " + PKG)
    shell("am start -n %s/%s" % (PKG, HOME_ACTIVITY))


def step_6_search():
    """The search screen opens and shows rows for a query (films from the real backend, videos from the stub)."""
    search_for("voyage", films=True)
    nodes, took = wait_for("rows for the query", lambda n: has_text(n, "The Long Voyage", exact=True) and has_text(n, "Videos", exact=True), timeout=30)
    log("rows after %.1f s" % took)
    nodes = dump()
    chips = [c for c in ("All", "Films", "Series", "YouTube") if not has_text(nodes, c, exact=True)]
    if chips:
        raise StepFailed("the category chips lack %s" % chips)
    if TOUCH:
        touch_back(pause=1.5)
        touch_back(pause=1.5)
    else:
        key("BACK", pause=1.5)
        key("BACK", pause=1.5)


def step_7_settings():
    """Settings opens from the rail and lists its entries."""
    shell("am start -n %s/%s" % (PKG, HOME_ACTIVITY))
    wait_for("the main screen", lambda n: text_of(n, "modern_top_bar_search"), timeout=20)
    if TOUCH:
        dismiss_account_picker()
        nodes, took = touch_rail_open("Settings")
    else:
        rail_focus("Settings")
        key("right", pause=1.0)
        nodes, took = wait_for("the settings entries", lambda n: has_text(n, "AI features") or has_text(n, "Updates") or has_text(n, "General"), timeout=20)
    log("settings after %.1f s: %s" % (took, sorted({x.text for x in nodes if x.text})[:8]))


def step_8_briefing():
    """A briefing opens full screen with its cover; Right or a right swipe flips to the next page; Back or an edge swipe returns."""
    shell("am start -n %s/%s" % (PKG, HOME_ACTIVITY))
    wait_for("the main screen", lambda n: text_of(n, "modern_top_bar_search"), timeout=20)
    shell("am start -n %s/%s" % (PKG, BRIEFING_HARNESS))
    droid.wait_activity("UtubotBriefingActivity", 15)
    nodes, took = wait_for("the briefing cover", lambda n: has_text(n, "1 / 11") or has_text(n, "Dunes"), timeout=30)
    log("briefing cover after %.1f s" % took)
    if TOUCH:
        width, height = screen_size()
        swipe(int(width * 0.25), height // 2, int(width * 0.75), height // 2, 300, pause=1.0)
    else:
        key("right", pause=1.0)
    nodes, took = wait_for("the second page", lambda n: has_text(n, "2 / 11"), timeout=10)
    log("second page after %.1f s" % took)
    if TOUCH:
        touch_back(pause=1.5)
    else:
        key("BACK", pause=1.5)
    if "UtubotBriefingActivity" in droid.top_activity():
        raise StepFailed("Back did not leave the briefing (top: %s)" % droid.top_activity())
    wait_for("the main screen again", lambda n: text_of(n, "modern_top_bar_search"), timeout=20)


STEPS = [("1", "app starts to the main screen", step_1_start), ("2", "film card opens details with streams", step_2_film_details),
         ("3", "play a stream, Back returns to the browse screen", step_3_play),
         ("3b", "sync a subtitle while the film plays, then undo it", sync_step),
         ("4", "build a cut, play it, Back returns", step_4_cut),
         ("5", "YouTube video opens and plays", step_5_youtube), ("6", "search shows rows", step_6_search),
         ("7", "settings opens", step_7_settings), ("8", "briefing opens, flips, Back returns", step_8_briefing)]


def version_of(apk):
    out = subprocess.run(["/opt/android-sdk/build-tools/36.0.0/aapt2", "dump", "badging", apk], capture_output=True, text=True).stdout
    m = re.search(r"versionName='([^']+)'", out)
    return m.group(1) if m else "unknown"


def main():
    results = []
    failed = False
    if ONLY and "1" not in ONLY:
        install_and_start()
        wait_for("the main screen", lambda n: text_of(n, "modern_top_bar_search"), timeout=60)
    for sid, title, fn in STEPS:
        if ONLY and sid not in ONLY:
            continue
        if failed:
            results.append({"step": sid, "title": title, "result": "skipped"})
            print("step %s SKIPPED: %s" % (sid, title))
            continue
        print("step %s: %s" % (sid, title), flush=True)
        t0 = time.time()
        try:
            fn()
            results.append({"step": sid, "title": title, "result": "pass", "seconds": round(time.time() - t0, 1)})
            print("step %s PASS (%.0f s)" % (sid, time.time() - t0), flush=True)
        except Exception as exc:  # noqa: BLE001 - every failure is a failed step with its evidence
            failed = True
            shot = droid.screenshot("FAIL-step-" + sid)
            with open(os.path.join(RUN, "logcat-step-%s.txt" % sid), "w") as f:
                f.write(shell("logcat -d -t 4000 | grep -v AccessibilityNodeInfoDumper"))
            with open(os.path.join(RUN, "player-log-step-%s.txt" % sid), "w") as f:
                f.write(shell("run-as %s cat files/utubot_player_log/events.log" % PKG))  # what the player says it did
            print("  focus: %s" % shell("dumpsys window | grep -m2 -E 'mCurrentFocus|mFocusedApp'").strip().replace("\n", " | "))
            texts = sorted({n.label() for n in dump() if n.label()})
            detail = str(exc) if isinstance(exc, StepFailed) else "".join(traceback.format_exception_only(type(exc), exc)).strip()
            results.append({"step": sid, "title": title, "result": "fail", "reason": detail, "screenshot": shot, "seconds": round(time.time() - t0, 1)})
            print("step %s FAIL: %s\n  screenshot: %s\n  on screen: %s" % (sid, detail, shot, texts[:30]), flush=True)
    version = version_of(APK)
    sha = hashlib.sha256(open(APK, "rb").read()).hexdigest()
    commit = subprocess.run(["git", "-C", REPO, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    dirty = bool(subprocess.run(["git", "-C", REPO, "status", "--porcelain", "--", "."], capture_output=True, text=True).stdout.strip())
    passed = not failed and not ONLY and all(r["result"] == "pass" for r in results)
    record = {"version": version, "result": "pass" if passed else "fail", "apk_sha256": sha, "commit": commit, "tree_dirty": dirty,
              "profile": "tablet-touch" if TOUCH else "tv-dpad",
              "finished": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "seconds": round(time.time() - int(os.environ["HP_START"]), 1), "steps": results}
    out = os.path.join(RESULTS, "pass-%s.json" % version if passed else "last-fail-%s.json" % version)
    with open(out, "w") as f:
        json.dump(record, f, indent=2)
    with open(os.path.join(RUN, "result.json"), "w") as f:
        json.dump(record, f, indent=2)
    print("RESULT %s for %s -> %s" % (record["result"].upper(), version, out))
    return 0 if passed else (0 if ONLY and not failed else 1)


if __name__ == "__main__":
    sys.exit(main())
