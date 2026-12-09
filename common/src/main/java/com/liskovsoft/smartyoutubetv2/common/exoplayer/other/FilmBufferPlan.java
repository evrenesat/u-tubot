package com.liskovsoft.smartyoutubetv2.common.exoplayer.other;

/**
 * How far ahead a film is read, sized from the stream's bitrate: the time target is the seconds the byte cap holds at that bitrate, at
 * most {@link #MAX_TARGET_MS}; a stall resumes after {@link #MIN_BUFFER_MS} of buffer, and playback after a rebuffer starts at
 * {@link #AFTER_REBUFFER_MS}. Unknown bitrates fall back to {@link #DEFAULT_TARGET_MS} so a film never gets less than the old 'medium'.
 */
public final class FilmBufferPlan {
    static final long MAX_TARGET_MS = 10 * 60_000L;
    static final int MIN_BUFFER_MS = 20_000;
    static final int AFTER_REBUFFER_MS = 15_000;
    static final int DEFAULT_TARGET_MS = 30_000;
    static final int BUFFER_FOR_PLAYBACK_MS = 2_500;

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
     * @return the time target in milliseconds, at least {@link #MIN_BUFFER_MS}
     */
    static int targetMs(long bitsPerS, long capBytes) {
        if (bitsPerS <= 0 || capBytes <= 0) {
            return DEFAULT_TARGET_MS;
        }

        long byCapMs = capBytes * 8_000L / bitsPerS;

        return (int) Math.max(MIN_BUFFER_MS, Math.min(MAX_TARGET_MS, byCapMs));
    }
}
