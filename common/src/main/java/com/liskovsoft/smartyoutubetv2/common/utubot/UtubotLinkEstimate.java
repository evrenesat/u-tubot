package com.liskovsoft.smartyoutubetv2.common.utubot;

import androidx.annotation.Nullable;

import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Iterator;
import java.util.List;

/**
 * The link's measured speed over the last {@link #WINDOW_MS}: the {@link #PERCENTILE}th percentile of the loads' throughputs, so one
 * slow sample never lowers it. Unknown until {@link #MIN_SAMPLES} loads are in the window.
 */
public final class UtubotLinkEstimate {
    public static final long WINDOW_MS = 20 * 60_000L;
    public static final int MIN_SAMPLES = 6;
    public static final int PERCENTILE = 90;
    private static final int MAX_SAMPLES = 200;
    /** Of the Wi-Fi link speed, the share a real link carries (802.11 overhead and sharing) */
    public static final double WIFI_SHARE = 0.7;

    private final ArrayDeque<long[]> mSamples = new ArrayDeque<>();

    /** Adds a load's throughput (bits per second) at a time; non-positive speeds are ignored */
    public synchronized void add(long atMs, long bitsPerS) {
        if (bitsPerS <= 0) {
            return;
        }

        mSamples.addLast(new long[]{atMs, bitsPerS});
        prune(atMs);

        while (mSamples.size() > MAX_SAMPLES) {
            mSamples.removeFirst();
        }
    }

    /** The high percentile of the window's throughputs (bits per second); 0 when too few loads are in it */
    public synchronized long p90(long nowMs) {
        prune(nowMs);
        List<Long> speeds = new ArrayList<>();

        for (long[] sample : mSamples) {
            speeds.add(sample[1]);
        }

        if (speeds.size() < MIN_SAMPLES) {
            return 0;
        }

        Collections.sort(speeds);
        int index = (int) Math.ceil(PERCENTILE / 100.0 * speeds.size()) - 1;

        return speeds.get(Math.max(0, index));
    }

    /**
     * The link speed a stream may use. The base is {@link #WIFI_SHARE} of the Wi-Fi link speed (Mbit/s, 0 when not on Wi-Fi), else
     * {@code fallback}. A measurement raises it (the best stream the link can play); only a real stall ({@code stalled}) lets a
     * measurement lower it.
     */
    public static long effective(long measuredBitsPerS, long wifiLinkMbps, long fallbackBitsPerS, boolean stalled) {
        long wifi = wifiLinkMbps > 0 ? (long) (wifiLinkMbps * 1_000_000L * WIFI_SHARE) : 0;
        long base = wifi > 0 ? wifi : fallbackBitsPerS;

        if (measuredBitsPerS <= 0) {
            return base;
        }

        if (stalled) {
            return base > 0 ? Math.min(base, measuredBitsPerS) : measuredBitsPerS;
        }

        return Math.max(base, measuredBitsPerS);
    }

    /** The window as "time,speed" pairs separated by ";" for the preferences, oldest first */
    public synchronized String encode() {
        StringBuilder builder = new StringBuilder();

        for (long[] sample : mSamples) {
            if (builder.length() > 0) {
                builder.append(';');
            }

            builder.append(sample[0]).append(',').append(sample[1]);
        }

        return builder.toString();
    }

    /** Reads what {@link #encode} wrote; bad pairs are skipped and the rest are kept oldest first */
    public static UtubotLinkEstimate decode(@Nullable String text) {
        UtubotLinkEstimate estimate = new UtubotLinkEstimate();

        if (text == null || text.isEmpty()) {
            return estimate;
        }

        List<long[]> pairs = new ArrayList<>();

        for (String pair : text.split(";")) {
            String[] parts = pair.split(",");

            if (parts.length != 2) {
                continue;
            }

            try {
                long at = Long.parseLong(parts[0]);
                long bitsPerS = Long.parseLong(parts[1]);

                if (bitsPerS > 0) {
                    pairs.add(new long[]{at, bitsPerS});
                }
            } catch (NumberFormatException e) {
                // A damaged pair is dropped
            }
        }

        Collections.sort(pairs, (a, b) -> Long.compare(a[0], b[0]));

        for (long[] pair : pairs) {
            estimate.add(pair[0], pair[1]);
        }

        return estimate;
    }

    private void prune(long nowMs) {
        Iterator<long[]> iterator = mSamples.iterator();

        while (iterator.hasNext()) {
            if (nowMs - iterator.next()[0] > WINDOW_MS) {
                iterator.remove();
            } else {
                break;
            }
        }
    }
}
