package com.liskovsoft.smartyoutubetv2.common.utubot.cache;

/**
 * The speed of the link as the bytes that came in the seconds the link was busy: seconds with no bytes (the downloader held back, the
 * buffer full) are left out, so a pause does not read as a slow link.
 */
public final class FilmCacheSpeed {
    private static final long BIN_MS = 1000;
    private static final int BINS = 20;
    private final long[] mBytes = new long[BINS];
    private final long[] mBin = new long[BINS];

    public FilmCacheSpeed() {
        java.util.Arrays.fill(mBin, -1);
    }

    public synchronized void record(long bytes, long nowMs) {
        long bin = nowMs / BIN_MS;
        int slot = (int) (bin % BINS);

        if (mBin[slot] != bin) {
            mBin[slot] = bin;
            mBytes[slot] = 0;
        }

        mBytes[slot] += bytes;
    }

    /** Bytes per second over the busy seconds of the last twenty, 0 when there were none */
    public synchronized double bytesPerSecond(long nowMs) {
        long current = nowMs / BIN_MS;
        long sum = 0;
        int busy = 0;

        for (int i = 0; i < BINS; i++) {
            if (mBin[i] >= 0 && current - mBin[i] < BINS && mBin[i] <= current && mBytes[i] > 0) {
                sum += mBytes[i];
                busy++;
            }
        }

        return busy == 0 ? 0 : sum * 1000.0 / (busy * BIN_MS);
    }
}
