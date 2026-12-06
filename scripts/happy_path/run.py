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
from droid import StepFailed, dump, focus_node, has_text, key, shell, wait_for  # noqa: E402

REPO = os.environ["HP_REPO"]
APK = os.environ["HP_APK"]
RESULTS = os.environ["HP_RESULTS"]
FILMS = os.environ["HP_FILMS"]
BACKEND = os.environ["HP_BACKEND"]
ONLY = {s for s in os.environ.get("HP_ONLY", "").split(",") if s}
PKG = droid.PKG
HOME_ACTIVITY = "com.liskovsoft.smartyoutubetv2.tv.launchers.HomeLauncherActivity"
HARNESS_ACTIVITY = "com.liskovsoft.smartyoutubetv2.tv.utubot.harness.CaptionsHarnessActivity"
DETAILS_BUDGET_S = 2.0
PLAYER_START_S = 30
CUT_BUILD_S = 90
FILM_TITLE = "Paper Moons"
SUBS_FILM_ID = "tt0000004"
SUBS_FILM_TITLE = "Glass Orchard"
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
    sidebar_open()
    nodes = dump()
    missing = [n for n in ("Home", "Shorts", "Music") if not has_text(nodes, n, exact=True)]
    if missing:
        raise StepFailed("the rail lacks %s" % missing)
    key("right", pause=0.5)


def step_2_film_details():
    """Films: the posters show; OK on a film card opens its details page with the title and the streams within 2 s."""
    go_to_films()
    nodes = dump()
    cards = [n for n in nodes if n.rid.endswith("modern_card_title") and n.text == FILM_TITLE]
    if not cards:
        raise StepFailed("no %s card in the Films rows" % FILM_TITLE)
    select_card(FILM_TITLE)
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


def back_to(activity, presses=5):
    """Back until `activity` is on top (the first Back in a player may only hide its controls)."""
    for _ in range(presses):
        if activity in droid.top_activity():
            time.sleep(1.0)
            return
        key("BACK", pause=1.8)
    if activity not in droid.top_activity():
        raise StepFailed("Back did not lead to %s (top: %s)" % (activity, droid.top_activity()))


def player_up(what):
    droid_wait = droid.wait_activity("ModernPlaybackActivity", PLAYER_START_S)
    log("%s: player after %.1f s" % (what, droid_wait))
    time.sleep(4)
    state = shell("dumpsys media_session | grep -A12 'package=%s' | grep -m1 PlaybackState" % PKG)
    if "PLAYING" not in state:
        raise StepFailed("%s: the player is not playing (%s)" % (what, state.strip()[:120]))
    if not droid.frames_advance(3.0, "frames-" + what.replace(" ", "-")):
        raise StepFailed("%s: the picture did not change in 3 s" % what)


def step_3_play():
    """Play: the player opens and the picture runs (position advances)."""
    key("DPAD_CENTER", pause=0)
    player_up("film")
    back_to("FilmDetailsActivity")
    back_to("ModernBrowseActivity")  # the details page too: the next step opens it afresh, as a viewer would
    wait_for("the Films rows again", lambda n: [x for x in n if x.rid.endswith("modern_card_title")], timeout=15)


def step_4_cut():
    """Cuts: the menu opens, a built-in preset builds with the stubbed model, the cut is ready and plays."""
    select_card(FILM_TITLE)
    key("DPAD_CENTER", pause=0)
    wait_for("the details page", lambda n: has_text(n, "Streams", exact=True) and any(x.text.endswith(" GB") for x in n), timeout=15)
    log("looking for the Cuts button")
    details_button("\u2702")
    log("on the Cuts button")
    key("DPAD_CENTER", pause=0)
    wait_for("the stream chooser", lambda n: has_text(n, "Cuts for which stream?"), timeout=15)
    key("DPAD_CENTER", pause=0)
    nodes, took = wait_for("the Director's cut menu", lambda n: has_text(n, "Director's cut", exact=True) and row_nodes(n, "Highlights in 5 min")[0], timeout=20)
    log("cut menu after %.1f s" % took)
    focus_node(lambda ns: [row_nodes(ns, "Highlights in 5 min")[0]] if row_nodes(ns, "Highlights in 5 min")[0] else [], "the Highlights row")
    key("DPAD_CENTER", pause=0)
    ready = re.compile(r"^\d+:\d\d of \d+:\d\d$")
    nodes, took = wait_for("the cut to be ready", lambda n: (row_nodes(n, "Highlights in 5 min")[1] is not None
                                                             and ready.match(row_nodes(n, "Highlights in 5 min")[1].text)), timeout=CUT_BUILD_S)
    nodes = dump()
    log("cut ready after %.1f s: %s" % (took, row_nodes(nodes, "Highlights in 5 min")[1].text))
    droid.screenshot("cut-ready")
    log("applying the ready cut")
    key("DPAD_CENTER", pause=1.5)
    key("BACK", pause=2)
    nodes = dump()
    if not has_text(nodes, FILM_TITLE, exact=True):
        key("BACK", pause=2)
    wait_for("the details page", lambda n: has_text(n, "Streams", exact=True), timeout=10)
    focus_node(lambda ns: [n for n in ns if n.text.startswith("▶")][:1], "the Play button")
    key("DPAD_CENTER", pause=0)
    player_up("cut")
    back_to("FilmDetailsActivity")
    back_to("ModernBrowseActivity")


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


def search_for(text, films=False):
    """From the main screen (or the Films section): the top bar's Search, the keyboard, the text, Enter."""
    shell("am start -n %s/%s" % (PKG, HOME_ACTIVITY))
    wait_for("the main screen", lambda n: text_of(n, "modern_top_bar_search"), timeout=20)
    if films:
        go_to_films()
    focus_node(lambda ns: text_of(ns, "modern_top_bar_search")[:1], "the search box")
    key("DPAD_CENTER", pause=1.5)
    wait_for("the search field", lambda n: text_of(n, "modern_search_field"), timeout=15)
    shell("input text %s" % text)
    time.sleep(0.8)
    key("ENTER", pause=0)


def step_5_youtube():
    """A YouTube video opens from the search rows (YouTube's answer is the stub); the player of the app then plays a local stream and its position advances."""
    search_for("lofi")
    nodes, took = wait_for("the YouTube rows", lambda n: has_text(n, "Videos", exact=True) and [x for x in n if x.rid.endswith("modern_card_title")], timeout=30)
    log("YouTube rows after %.1f s" % took)
    focus_node(lambda ns: [n for n in ns if n.rid.endswith("modern_card_title") and "lofi" in n.text.lower()][:1], "a video card")
    key("DPAD_CENTER", pause=0)
    droid.wait_activity("ModernPlaybackActivity", 20)
    log("the video opened the player screen")
    key("BACK", pause=2)
    droid.shell("am force-stop " + PKG)
    shell("am start -n %s/%s --es video_id harnessHp --es url http://10.0.2.2:%s/media/film.mp4" % (PKG, HARNESS_ACTIVITY, FILMS))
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
    key("BACK", pause=1.5)
    key("BACK", pause=1.5)


def step_7_settings():
    """Settings opens from the rail and lists its entries."""
    shell("am start -n %s/%s" % (PKG, HOME_ACTIVITY))
    wait_for("the main screen", lambda n: text_of(n, "modern_top_bar_search"), timeout=20)
    rail_focus("Settings")
    key("right", pause=1.0)
    nodes, took = wait_for("the settings entries", lambda n: has_text(n, "AI features") or has_text(n, "Updates") or has_text(n, "General"), timeout=20)
    log("settings after %.1f s: %s" % (took, sorted({x.text for x in nodes if x.text})[:8]))


def subtitles_button():
    return [n for n in dump() if n.desc == "Subtitles"]


def open_subtitles_menu():
    """The player's controls, then the Subtitles button of the bar (the icon's content description is "Subtitles"; its label is painted
    on a canvas, so the text is not in the dump). OK opens the picker, which opens on its own page of categories: "Subtitles" (the
    chosen track as its summary), "Subtitle delay (from the internet)", then the subtitle style."""
    if not subtitles_button():
        key("up", pause=1.0)
    focus_node(lambda ns: [n for n in ns if n.desc == "Subtitles"][:1], "the Subtitles button of the player", max_presses=30)
    key("DPAD_CENTER", pause=1.0)
    wait_for("the picker's categories", lambda n: has_text(n, "Subtitle delay (from the internet)", exact=True) or None, timeout=15)


def open_subtitles_category():
    """The "Subtitles" row of the picker opens its list of tracks (Off, the file's tracks, the internet's); returns the list's rows."""
    focus_node(lambda ns: [n for n in ns if n.rid.endswith("modern_dialog_page_row_title") and n.text == "Subtitles"][:1],
               "the Subtitles row of the picker", max_presses=20)
    key("DPAD_CENTER", pause=1.0)
    nodes, _ = wait_for("the track list", lambda n: has_text(n, "Off", exact=True) and has_text(n, "In the file:") or None, timeout=15)
    return nodes


def track_rows(nodes):
    """The lines of the track list in screen order (the options list: its titles, not the page's other texts)"""
    rows = sorted([n for n in nodes if n.rid.endswith("modern_dialog_page_row_title") and n.text], key=lambda n: n.t)
    return [n.text for n in rows]


def embedded_lines(nodes):
    """The lines of the file's group: the rows after "Off" up to the first one from the internet (the "In the file:" prefix is on each)"""
    texts = track_rows(nodes)
    out = []
    for text in texts[texts.index("Off") + 1:] if "Off" in texts else []:
        if text.startswith("From the internet"):
            break
        if text.startswith("In the file:"):
            out.append(text[len("In the file:"):].strip())
    return out


def checked_line(nodes):
    """The track line whose row carries the radio mark (the row is checked; its title is the line's text)"""
    marked = []
    for title in [n for n in nodes if n.rid.endswith("modern_dialog_page_row_title") and n.text.startswith("In the file:")]:
        if any(n.checked and n.l <= title.cx <= n.r and n.t <= title.cy <= n.b for n in nodes):
            marked.append(title.text[len("In the file:"):].strip())
    return marked


def select_line(text):
    focus_node(lambda ns: [n for n in ns if n.rid.endswith("modern_dialog_page_row_title") and n.text == "In the file: " + text][:1],
               "the %s subtitle line" % text, max_presses=30)
    key("DPAD_CENTER", pause=1.0)


def close_picker():
    """Back until no picker row is on the screen (the picker stays open after a track is chosen), then the controls are hidden."""
    for _ in range(5):
        if not [n for n in dump() if n.rid.endswith("modern_dialog_page_row_title")]:
            break
        key("BACK", pause=1.2)
    else:
        raise StepFailed("the subtitle picker did not close")
    if subtitles_button():
        key("BACK", pause=1.0)
    time.sleep(6)  # the controls go on their own a few seconds after the last key


def card_on_screen(nodes, title):
    return [n for n in nodes if n.rid.endswith("modern_card_title") and n.text == title][:1]


def reveal_card(title, max_down=4, max_right=8):
    """The Films rows scroll: a card below the fold (or to the right of the row) is not in the dump. Press down, then right, until its title
    is on the screen; the fast path returns at once when it is already there."""
    nodes = dump()
    for key_name, limit in (("down", max_down), ("right", max_right)):
        for _ in range(limit):
            if card_on_screen(nodes, title):
                return
            key(key_name, pause=1.0)
            nodes = dump()
    if not card_on_screen(nodes, title):
        raise StepFailed("the %s card never scrolled into view" % title)


def select_card(title):
    reveal_card(title)
    focus_node(lambda ns: card_on_screen(ns, title), "the %s card" % title)


def open_film_player(what, title=FILM_TITLE):
    """From the main screen: the Films rows, the film's details, its Play button, the player (the picture runs)."""
    go_to_films()
    select_card(title)
    key("DPAD_CENTER", pause=0)
    wait_for("the details page", lambda n: has_text(n, "Streams", exact=True) and any(x.text.endswith(" GB") for x in n), timeout=15)
    focus_node(lambda ns: [n for n in ns if n.text.startswith("\u25b6")][:1], "the Play button")
    key("DPAD_CENTER", pause=0)
    player_up(what)


def step_8_embedded_subtitles():
    """A film whose stream carries four embedded tracks, in the file's order: Czech forced, Czech, English [CC] and a PGS image track.
    The Subtitles picker lists the text tracks with the viewer's language first, marks the forced one and names the image one
    unsupported (it cannot be chosen). The film is SUBS_FILM_TITLE, which no earlier step gives a cut. English turns on and its cues are drawn; the remembered track then turns on again when the film
    opens, with its stored track id changed so the remembered language decides: the Czech full track (not its forced one) is marked."""
    shell("am start -n %s/%s" % (PKG, HOME_ACTIVITY))
    wait_for("the main screen", lambda n: text_of(n, "modern_top_bar_search"), timeout=20)
    subs_stream(True)
    try:
        open_film_player("embedded subtitles", SUBS_FILM_TITLE)
        if [n for n in dump() if n.text.startswith("Cut:")]:
            raise StepFailed("the film plays a cut, the subtitle step needs a film without one")
        open_subtitles_menu()
        lines = embedded_lines(open_subtitles_category())
        log("the menu lists: %s" % lines)
        expected = ["English - SRT", "English: image subtitles (not supported)", "Czech - SRT", "Czech (forced) - SRT"]
        if lines != expected:
            raise StepFailed("the embedded tracks are %s, not %s" % (lines, expected))
        check_track_log()
        select_line("English - SRT")
        if checked_line(dump()) != ["English - SRT"]:
            raise StepFailed("the radio mark did not move to the English track: %s" % checked_line(dump()))
        select_line("English: image subtitles (not supported)")
        if checked_line(dump()) != ["English - SRT"]:
            raise StepFailed("the radio mark moved to the image track: %s" % checked_line(dump()))
        log("English chosen (the image track did not take the mark); waiting for its cues to be drawn")
        close_picker()
        cue_on_screen()
        back_to("FilmDetailsActivity")
        back_to("ModernBrowseActivity")
        reopen_remembered()
    finally:
        subs_stream(False)


def check_track_log():
    """The film's start wrote its count of the file's tracks to the UtubotFilms log: four embedded, one of them an image track"""
    out = shell("logcat -d -s UtubotFilms:I | tail -n 200")
    if "subtitle tracks: embedded 4, unsupported 1" not in out:
        raise StepFailed("the UtubotFilms log has no 'subtitle tracks: embedded 4, unsupported 1' line")


def tamper_stored_track():
    """The title's stored choice keeps the Czech language but a track id the file does not have (as after a re-mux): the remembered
    language must decide. The app is stopped while its preferences are written."""
    shell("am force-stop " + PKG)
    xml = ("<?xml version='1.0' encoding='utf-8' standalone='yes' ?>\n<map>\n"
           "    <string name=\"%s\">embedded\t0:99\tcze\t0</string>\n</map>\n") % SUBS_FILM_ID
    p = subprocess.run(["adb", "-s", droid.SERIAL, "shell", "run-as %s sh -c 'mkdir -p shared_prefs; cat > shared_prefs/utubot_film_subtitles.xml'" % PKG],
                       input=xml.encode(), capture_output=True, env=dict(os.environ, HOME=os.environ["HP_ADB_HOME"]))
    if p.returncode:
        raise StepFailed("could not write the remembered choice: %s" % p.stderr.decode()[:200])
    shell("am start -n %s/%s" % (PKG, HOME_ACTIVITY))
    wait_for("the main screen", lambda n: text_of(n, "modern_top_bar_search"), timeout=30)


def reopen_remembered():
    """The film opens again after the app restarted, the stored track id is not in the file: the remembered language turns on the
    Czech full track (not the forced one), its cues are drawn, and the picker marks that line."""
    tamper_stored_track()
    subs_stream(True)
    open_film_player("remembered subtitles", SUBS_FILM_TITLE)
    open_subtitles_menu()
    lines = embedded_lines(open_subtitles_category())
    marked = checked_line(dump())
    if marked != ["Czech - SRT"]:
        raise StepFailed("the remembered Czech track is not the one on (marked: %s; lines: %s)" % (marked, lines))
    close_picker()
    cue_on_screen()
    log("the remembered Czech full track is on again")


def cue_on_screen():
    """The English and Czech cues run 4 s every 10 s over the whole film, and the picker and the controls are closed before this. A
    sample in 25 s always meets one. SubtitleView paints the text on a canvas, so the uiautomator dump cannot read it; the check is
    on the pixels of the bottom band, not the words."""
    deadline = time.time() + 25
    while time.time() < deadline:
        shot = droid.screenshot("embedded-cue")
        if drawn_band(shot):
            return
        time.sleep(0.8)
    raise StepFailed("no subtitle text is drawn in the bottom band of the picture within 25 s")


def drawn_band(path):
    """True when the bottom band of the screenshot has bright text pixels: the cue (white) on the picture"""
    from PIL import Image
    img = Image.open(path).convert("L")
    w, h = img.size
    band = img.crop((int(w * 0.15), int(h * 0.78), int(w * 0.85), int(h * 0.94)))
    bright = sum(1 for p in band.getdata() if p > 200)
    return bright > 400


def subs_stream(on):
    urllib.request.urlopen("http://127.0.0.1:%s/__mock/subs?on=%d" % (FILMS, 1 if on else 0), timeout=5).read()


STEPS = [("1", "app starts to the main screen", step_1_start), ("2", "film card opens details with streams", step_2_film_details),
         ("3", "play a stream, the picture runs", step_3_play), ("4", "build a cut, play it", step_4_cut),
         ("5", "YouTube video opens and plays", step_5_youtube), ("6", "search shows rows", step_6_search),
         ("7", "settings opens", step_7_settings), ("8", "embedded subtitles listed and drawn", step_8_embedded_subtitles)]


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
