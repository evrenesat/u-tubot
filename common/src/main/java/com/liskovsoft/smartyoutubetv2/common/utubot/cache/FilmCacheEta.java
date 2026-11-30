package com.liskovsoft.smartyoutubetv2.common.utubot.cache;

/**
 * How long to wait before the rest of the film plays smoothly. The playback eats the bytes at the stream's bitrate; the download
 * brings them at its speed. Starting after a wait {@code w}, the cache never runs dry when, at the end of the film, what was fetched
 * covers what was played: {@code ahead + speed * (w + remaining / bitrate) >= remaining}. A faster download than the bitrate
 * needs no wait.
 */
public final class FilmCacheEta {
    public static final long UNKNOWN = -1;
    /** The measured speed is trusted this much */
    public static final double SPEED_SAFETY = 0.9;

    private FilmCacheEta() {
    }

    /**
     * @param remainingBytes the bytes still to play (the kept parts ahead with a cut)
     * @param aheadBytes the part of them already in the cache, from the playhead on without a hole
     * @param speedBytesPerSec the measured download speed
     * @param bitrateBytesPerSec the stream's size over its length
     * @return seconds to wait, 0 when it plays smoothly now, {@link #UNKNOWN} without a speed or a bitrate
     */
    public static long waitSeconds(long remainingBytes, long aheadBytes, double speedBytesPerSec, double bitrateBytesPerSec) {
        if (remainingBytes <= 0 || aheadBytes >= remainingBytes) {
            return 0;
        }

        if (speedBytesPerSec <= 0 || bitrateBytesPerSec <= 0) {
            return UNKNOWN;
        }

        double speed = speedBytesPerSec * SPEED_SAFETY;
        double wait = (remainingBytes - aheadBytes) / speed - remainingBytes / bitrateBytesPerSec;

        return wait <= 0 ? 0 : (long) Math.ceil(wait);
    }

    /** Whole minutes to say to the viewer, at least one */
    public static int minutes(long seconds) {
        return (int) Math.max(1, (seconds + 59) / 60);
    }

    public static double bitrate(long sizeBytes, long durationMs) {
        return sizeBytes <= 0 || durationMs <= 0 ? 0 : sizeBytes * 1000.0 / durationMs;
    }
}
