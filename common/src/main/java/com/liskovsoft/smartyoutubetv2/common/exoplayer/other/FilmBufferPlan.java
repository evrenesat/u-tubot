package com.liskovsoft.smartyoutubetv2.common.exoplayer.other;

/**
 * How far ahead a film is read, sized from the stream's bitrate: the time target is the seconds the byte cap holds at that bitrate, at
 * most {@link #MAX_TARGET_MS} and never below the level's floor ({@link #DEFAULT_TARGET_MS} on Auto, {@link #HIGH_TARGET_MS} on
 * High, {@link #HIGHEST_TARGET_MS} on Highest). Playback starts after the level's threshold ({@link #MIN_BUFFER_MS} on Auto,
 * {@link #HIGH_START_MS} on High, {@link #HIGHEST_START_MS} on Highest), and after a rebuffer at that threshold times the
 * {@link #AFTER_REBUFFER_MS}/{@link #MIN_BUFFER_MS} ratio; when the byte cap holds less than that at the bitrate, the threshold is
 * what the cap holds with {@link #CAP_HOLD_SHARE_PERCENT} margin. Unknown bitrates fall back to the level's target floor.
 */
public final class FilmBufferPlan {
    /** The viewer's choice: Auto keeps the original rule, High and Highest ask for a longer start and a further target */
    public enum Level {
        AUTO("auto"),
        HIGH("high"),
        HIGHEST("highest");

        private final String mValue;

        Level(String value) {
            mValue = value;
        }

        public String wire() {
            return mValue;
        }

        /** Unknown values read as Auto */
        public static Level fromWire(String value) {
            for (Level level : values()) {
                if (level.mValue.equals(value)) {
                    return level;
                }
            }

            return AUTO;
        }
    }

    static final long MAX_TARGET_MS = 10 * 60_000L;
    static final int MIN_BUFFER_MS = 20_000;
    static final int AFTER_REBUFFER_MS = 15_000;
    static final int DEFAULT_TARGET_MS = 30_000;
    /** High: a 40 s start threshold and a 90 s target floor (assumed values of UTB-1335-1) */
    static final int HIGH_START_MS = 40_000;
    static final int HIGH_TARGET_MS = 90_000;
    /** Highest: a 60 s start threshold and a 180 s target floor (assumed values of UTB-1335-1) */
    static final int HIGHEST_START_MS = 60_000;
    static final int HIGHEST_TARGET_MS = 180_000;
    /** Of what the byte cap holds at the bitrate, the share a start threshold may wait for: a margin so the cap cannot hold it out */
    static final int CAP_HOLD_SHARE_PERCENT = 90;
    /** Buffer lost before loading resumes after it stopped at the target (no loading on/off at the boundary) */
    static final int HYSTERESIS_MS = 5_000;

    /** The bitrate of the film being played, 0 for any other video (the YouTube path keeps its own buffer) */
    private static volatile long sFilmBitsPerS;
    /** The viewer's Film buffer setting, Auto until the player reads another */
    private static volatile Level sLevel = Level.AUTO;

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

    /** Sets the Film buffer level; null reads as Auto */
    public static void setLevel(Level level) {
        sLevel = level == null ? Level.AUTO : level;
    }

    /** Sets the Film buffer level from the stored string; unknown strings read as Auto */
    public static void setLevel(String level) {
        setLevel(Level.fromWire(level));
    }

    static Level level() {
        return sLevel;
    }

    /**
     * @param bitsPerS  the stream's average bitrate, 0 when unknown
     * @param capBytes  the byte cap of the buffer (see LoadBudget)
     * @return the time target in milliseconds, at least the level's floor and at most {@link #MAX_TARGET_MS}
     */
    static int targetMs(long bitsPerS, long capBytes) {
        int floorMs = targetFloorMs(sLevel);

        if (bitsPerS <= 0 || capBytes <= 0) {
            return floorMs;
        }

        long byCapMs = capBytes * 8_000L / bitsPerS;

        return (int) Math.max(floorMs, Math.min(MAX_TARGET_MS, byCapMs));
    }

    /**
     * The buffer playback waits for before starting (or after a rebuffer): the level's threshold (or the threshold times the
     * rebuffer ratio), unless the byte cap holds less than that at the bitrate, then what it holds with the margin.
     */
    static int startMs(long bitsPerS, long capBytes, boolean rebuffering) {
        int startThresholdMs = startThresholdMs(sLevel);
        int wantedMs = rebuffering ? rebufferThresholdMs(startThresholdMs) : startThresholdMs;

        if (bitsPerS <= 0 || capBytes <= 0) {
            return wantedMs;
        }

        long capHoldMs = capBytes * 8_000L / bitsPerS;
        long withMarginMs = capHoldMs * CAP_HOLD_SHARE_PERCENT / 100;

        return (int) Math.min(wantedMs, withMarginMs);
    }

    private static int targetFloorMs(Level level) {
        switch (level) {
            case HIGH:
                return HIGH_TARGET_MS;
            case HIGHEST:
                return HIGHEST_TARGET_MS;
            default:
                return DEFAULT_TARGET_MS;
        }
    }

    private static int startThresholdMs(Level level) {
        switch (level) {
            case HIGH:
                return HIGH_START_MS;
            case HIGHEST:
                return HIGHEST_START_MS;
            default:
                return MIN_BUFFER_MS;
        }
    }

    private static int rebufferThresholdMs(int startThresholdMs) {
        return (int) Math.round(startThresholdMs * AFTER_REBUFFER_MS / (double) MIN_BUFFER_MS);
    }
}
