package com.liskovsoft.smartyoutubetv2.common.exoplayer.other;

/**
 * How far ahead a film is read, sized from the stream's bitrate: the time target is the seconds the byte cap holds at that bitrate, at
 * most {@link #MAX_TARGET_MS} and never below {@link #DEFAULT_TARGET_MS} (the old 'medium' 30 s). Playback starts after
 * {@link #MIN_BUFFER_MS} of buffer, and after a rebuffer at {@link #AFTER_REBUFFER_MS}; when the byte cap holds less than that at the
 * bitrate, the threshold is what the cap holds with {@link #CAP_HOLD_SHARE_PERCENT} margin. Unknown bitrates fall back to
 * {@link #DEFAULT_TARGET_MS}.
 */
public final class FilmBufferPlan {
    static final long MAX_TARGET_MS = 10 * 60_000L;
    static final int MIN_BUFFER_MS = 20_000;
    static final int AFTER_REBUFFER_MS = 15_000;
    static final int DEFAULT_TARGET_MS = 30_000;
    /** Of what the byte cap holds at the bitrate, the share a start threshold may wait for: a margin so the cap cannot hold it out */
    static final int CAP_HOLD_SHARE_PERCENT = 90;
    /** Buffer lost before loading resumes after it stopped at the target (no loading on/off at the boundary) */
    static final int HYSTERESIS_MS = 5_000;

    /** The bitrate of the film being played, 0 for any other video (the YouTube path keeps its own buffer) */
    private static volatile long sFilmBitsPerS;

    private FilmBufferPlan() {
    }

    /** Sets the bitrate of the film being played (its size over its running time); 0 clears it for another video */
    public static void setFilmBitsPerS(long bitsPerS) {
        sFilmBitsPerS = Math.max(0, bitsPerS);
    }

    /** The bitrate of the film being played, 0 when the video is not a film */
    static long filmBitsPerS() {
        return sFilmBitsPerS;
    }

    /**
     * @param bitsPerS  the stream's average bitrate, 0 when unknown
     * @param capBytes  the byte cap of the buffer (see LoadBudget)
     * @return the time target in milliseconds, at least {@link #DEFAULT_TARGET_MS}
     */
    static int targetMs(long bitsPerS, long capBytes) {
        if (bitsPerS <= 0 || capBytes <= 0) {
            return DEFAULT_TARGET_MS;
        }

        long byCapMs = capBytes * 8_000L / bitsPerS;

        return (int) Math.max(DEFAULT_TARGET_MS, Math.min(MAX_TARGET_MS, byCapMs));
    }

    /**
     * The buffer playback waits for before starting (or after a rebuffer): {@link #MIN_BUFFER_MS} / {@link #AFTER_REBUFFER_MS},
     * unless the byte cap holds less than that at the bitrate, then what it holds with the margin.
     */
    static int startMs(long bitsPerS, long capBytes, boolean rebuffering) {
        int wantedMs = rebuffering ? AFTER_REBUFFER_MS : MIN_BUFFER_MS;

        if (bitsPerS <= 0 || capBytes <= 0) {
            return wantedMs;
        }

        long capHoldMs = capBytes * 8_000L / bitsPerS;
        long withMarginMs = capHoldMs * CAP_HOLD_SHARE_PERCENT / 100;

        return (int) Math.min(wantedMs, withMarginMs);
    }
}
