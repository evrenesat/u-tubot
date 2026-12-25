package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;
import android.content.SharedPreferences;
import android.net.wifi.WifiInfo;
import android.net.wifi.WifiManager;

import androidx.annotation.Nullable;
import androidx.annotation.VisibleForTesting;

/**
 * The TV's link as measured by its own loads: each large media load's throughput goes into a {@link UtubotLinkEstimate} that is kept in
 * the preferences, so the next start knows the link before its first load. A real film stall is recorded too, the only time a
 * measurement may lower the limit. Read once as a {@link Reading} by {@link UtubotFilmDevice} and the stall record.
 */
public final class UtubotLinkMeter {
    private static final String PREFS_NAME = "utubot_link";
    private static final String KEY_SAMPLES = "samples";
    private static final String KEY_STALLED_AT = "stalledAt";
    /** A load smaller than this has too few bytes to tell a speed: only large loads are kept */
    private static final long MIN_LOAD_BYTES = 1024 * 1024;

    /** The window is written at most this often; a process death loses at most this much of it */
    private static final long SAVE_EVERY_MS = 15_000;

    private static UtubotLinkEstimate sEstimate;
    private static long sStalledAt;
    private static long sLastSaveMs;

    /** One look at the link: the measured speed, the Wi-Fi speed, band and signal, and whether a film stalled recently */
    public static final class Reading {
        public final long measuredBitsPerS;
        public final long wifiLinkMbps;
        public final String wifiBand;
        public final int wifiRssi;
        public final boolean stalled;

        private Reading(long measuredBitsPerS, long wifiLinkMbps, String wifiBand, int wifiRssi, boolean stalled) {
            this.measuredBitsPerS = measuredBitsPerS;
            this.wifiLinkMbps = wifiLinkMbps;
            this.wifiBand = wifiBand;
            this.wifiRssi = wifiRssi;
            this.stalled = stalled;
        }
    }

    private UtubotLinkMeter() {
    }

    /** Records a large media load of {@code bytes} that took {@code durationMs}; ignored when it cannot tell a speed */
    public static synchronized void onLoad(@Nullable Context context, long bytes, long durationMs) {
        if (bytes < MIN_LOAD_BYTES || durationMs <= 0) {
            return;
        }

        long now = System.currentTimeMillis();
        SharedPreferences prefs = sEstimate == null && context != null ? prefs(context) : null;
        UtubotLinkEstimate estimate = estimate(prefs);
        estimate.add(now, bytes * 8_000L / durationMs);

        if (context != null && now - sLastSaveMs >= SAVE_EVERY_MS) {
            sLastSaveMs = now;
            (prefs != null ? prefs : prefs(context)).edit().putString(KEY_SAMPLES, estimate.encode()).apply();
        }
    }

    /** Records a real film stall: from then on (within the window) a measurement may lower the stream limit */
    public static synchronized void onStall(@Nullable Context context) {
        long now = System.currentTimeMillis();
        sStalledAt = now;
        SharedPreferences prefs = context == null ? null : prefs(context);

        if (prefs != null) {
            prefs.edit().putLong(KEY_STALLED_AT, now).apply();
        }
    }

    /** Reads the meter and the Wi-Fi radio once: measured speed, Wi-Fi speed, band, signal and whether a stall was recent */
    public static synchronized Reading read(@Nullable Context context) {
        long now = System.currentTimeMillis();
        SharedPreferences prefs = sEstimate == null && context != null ? prefs(context) : null;
        UtubotLinkEstimate estimate = estimate(prefs);
        WifiInfo info = wifiInfo(context);
        boolean stalled = sStalledAt > 0 && now - sStalledAt <= UtubotLinkEstimate.WINDOW_MS;

        return new Reading(estimate.p90(now), info == null ? 0 : info.getLinkSpeed(), band(info),
                info == null ? 0 : info.getRssi(), stalled);
    }

    @Nullable
    private static WifiInfo wifiInfo(@Nullable Context context) {
        if (context == null) {
            return null;
        }

        try {
            WifiManager wifi = (WifiManager) context.getApplicationContext().getSystemService(Context.WIFI_SERVICE);
            WifiInfo info = wifi == null ? null : wifi.getConnectionInfo();

            if (info == null || info.getNetworkId() == -1 || info.getLinkSpeed() <= 0) {
                return null;
            }

            return info;
        } catch (SecurityException | IllegalStateException e) {
            return null;
        }
    }

    private static String band(@Nullable WifiInfo info) {
        if (info == null || info.getFrequency() <= 0) {
            return "";
        }

        return info.getFrequency() < 3000 ? "2.4" : info.getFrequency() < 6000 ? "5" : "6";
    }

    private static UtubotLinkEstimate estimate(@Nullable SharedPreferences prefs) {
        if (sEstimate != null) {
            return sEstimate;
        }

        if (prefs == null) {
            return UtubotLinkEstimate.decode(null);
        }

        sEstimate = UtubotLinkEstimate.decode(prefs.getString(KEY_SAMPLES, null));
        sStalledAt = prefs.getLong(KEY_STALLED_AT, 0);

        return sEstimate;
    }

    private static SharedPreferences prefs(Context context) {
        return context.getApplicationContext().getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE);
    }

    @VisibleForTesting
    public static synchronized void resetForTesting() {
        sEstimate = null;
        sStalledAt = 0;
        sLastSaveMs = 0;
    }
}
