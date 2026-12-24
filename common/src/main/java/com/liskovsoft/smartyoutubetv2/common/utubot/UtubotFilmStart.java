package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.os.SystemClock;
import android.util.Log;

import androidx.annotation.Nullable;
import androidx.annotation.VisibleForTesting;

/**
 * Where the first seconds of a film go, in logcat: one line per phase with the milliseconds since the film's source was opened and the
 * milliseconds since the line before, one for the subtitle (carried by the first source, or merged in while the film plays, and whether
 * that opened the source again), and one for every buffering, said as a gap before or after the first frame. Read with
 * {@code adb logcat -s UtubotFilmStart}.
 * <p>
 * A film's startup is one source and one prepare: a second prepare is a dropped buffer, the loading pause of UTB-1017. Nothing is
 * written to a file and no address, token or title goes in a line: this is the reading of a device run, not a report.
 */
public final class UtubotFilmStart {
    public static final String TAG = "UtubotFilmStart";
    public static final String PHASE_PREPARE = "prepare";
    public static final String PHASE_FIRST_FRAME = "first frame";
    public static final String PHASE_PLAYING = "playing";
    /** The subtitle of the film: when it reached the player and whether the source was opened again for it */
    public static final String PHASE_SUBTITLE = "subtitle attach";
    /** A buffering that ended: the pause the viewer sees, however long it was */
    public static final String PHASE_GAP = "gap";
    private static final String NOTHING = "-";
    private static Clock sClock = SystemClock::elapsedRealtime;
    private static Line sLine = text -> Log.i(TAG, text);
    private static boolean sOpen;
    private static long sBeginMs;
    private static long sLastMs;
    private static long sPrepareMs = -1;
    private static long sSubtitleMs = -1;
    private static boolean sSubtitleReopened;
    private static long sFirstFrameMs = -1;
    private static long sGapMs;
    private static long sGapSinceMs = -1;
    private static boolean sCarried;

    private UtubotFilmStart() {
    }

    /** What a line says about the film: its kind and, for an episode, its numbers. Never its name and never an address. */
    public static String describe(UtubotFilmPlay film) {
        if (film == null) {
            return null;
        }

        return film.isSeries() && film.season > 0
                ? String.format(java.util.Locale.US, "series S%02dE%02d", film.season, film.episode) : "film";
    }

    /** What the film's first source carried: its own subtitle, when its file was on the TV already (see UtubotFilmSubtitles.carriedChoice) */
    public static void carriedSubtitle(boolean carried) {
        sCarried = carried;
    }

    /** The film's source is about to be opened: every number of the lines that follow is from here */
    public static void begin(@Nullable String detail) {
        long now = sClock.now();

        if (sOpen) {
            summary();
        }

        sOpen = true;
        sBeginMs = now;
        sLastMs = now;
        sPrepareMs = -1;
        sSubtitleMs = -1;
        sSubtitleReopened = false;
        sFirstFrameMs = -1;
        sGapMs = 0;
        sGapSinceMs = -1;
        sCarried = false;
        write("begin" + (detail == null || detail.isEmpty() ? "" : " " + detail));
    }

    /** One phase of the startup: prepare, first frame, playing */
    public static void phase(String name) {
        phase(name, null);
    }

    public static void phase(String name, @Nullable String detail) {
        if (!sOpen) {
            return;
        }

        if (PHASE_PREPARE.equals(name)) {
            sPrepareMs = sClock.now();
        } else if (PHASE_FIRST_FRAME.equals(name)) {
            if (sFirstFrameMs >= 0) {
                return; // the player renders a first frame again after a surface change; the start has one
            }

            sFirstFrameMs = sClock.now();
        }

        write(name + at() + (detail == null || detail.isEmpty() ? "" : " " + detail));
    }

    /**
     * The subtitle reached the player.
     *
     * @param reopened the source was opened again for it: its buffer is dropped, the pause of UTB-1017
     */
    public static void subtitle(boolean reopened, @Nullable String detail) {
        if (!sOpen) {
            return;
        }

        sSubtitleMs = sClock.now();
        sSubtitleReopened |= reopened;
        write(PHASE_SUBTITLE + at() + " " + (reopened ? "reopened" : "selected")
                + (detail == null || detail.isEmpty() ? "" : " " + detail));
    }

    /** The player is buffering: the start of a gap, closed by {@link #gapEnded(String)} */
    public static void gapStarted() {
        if (sOpen && sGapSinceMs < 0) {
            sGapSinceMs = sClock.now();
        }
    }

    /** Whether a gap is open, so its detail is only built when one ends */
    public static boolean isGapOpen() {
        return sOpen && sGapSinceMs >= 0;
    }

    /** A buffering ended: one line with how long the pause was, and the position it happened at is the player's own log */
    public static void gapEnded() {
        gapEnded(null);
    }

    public static void gapEnded(@Nullable String detail) {
        if (!sOpen || sGapSinceMs < 0) {
            return;
        }

        long now = sClock.now();
        long gap = now - sGapSinceMs;
        boolean started = sFirstFrameMs < 0 || sGapSinceMs < sFirstFrameMs;

        sGapSinceMs = -1;
        sGapMs += gap;
        write(PHASE_GAP + at() + " " + gap + " ms" + (started ? " before the first frame" : " after the first frame")
                + (detail == null || detail.isEmpty() ? "" : " " + detail));
    }

    /** The last line of a start: where its phases landed and how much it paused */
    public static void summary() {
        if (!sOpen) {
            return;
        }

        gapEnded();
        sOpen = false;
        write("end prepare " + (sPrepareMs < 0 ? NOTHING : sPrepareMs - sBeginMs) + " ms, first frame "
                + (sFirstFrameMs < 0 ? NOTHING : sFirstFrameMs - sBeginMs) + " ms, subtitle "
                + (sSubtitleMs < 0 ? NOTHING : sSubtitleMs - sBeginMs) + " ms"
                + (sSubtitleReopened ? " reopened" : " no re-open") + (sCarried ? " carried by the first source" : "")
                + ", gaps " + sGapMs + " ms");
    }

    /** {@code +N ms (+M)}: the milliseconds since the source was opened and since the line before */
    private static String at() {
        long now = sClock.now();
        String text = " +" + (now - sBeginMs) + " ms (+" + (now - sLastMs) + ")";

        sLastMs = now;

        return text;
    }

    private static void write(String text) {
        sLine.write(text);
    }

    interface Clock {
        long now();
    }

    interface Line {
        void write(String text);
    }

    @VisibleForTesting
    static void useForTesting(@Nullable Clock clock, @Nullable Line line) {
        sClock = clock != null ? clock : SystemClock::elapsedRealtime;
        sLine = line != null ? line : text -> Log.i(TAG, text);
        sOpen = false;
        sBeginMs = 0;
        sLastMs = 0;
        sSubtitleMs = -1;
        sSubtitleReopened = false;
        sFirstFrameMs = -1;
        sGapMs = 0;
        sGapSinceMs = -1;
    }

    @VisibleForTesting
    static long beginMs() {
        return sBeginMs;
    }

    @VisibleForTesting
    static boolean isOpen() {
        return sOpen;
    }
}