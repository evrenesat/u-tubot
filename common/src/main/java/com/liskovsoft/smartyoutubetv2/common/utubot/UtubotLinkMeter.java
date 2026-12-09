package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;
import android.content.SharedPreferences;
import android.net.wifi.WifiInfo;
import android.net.wifi.WifiManager;

import androidx.annotation.Nullable;

/**
 * The TV's link as measured by its own loads: each media load's throughput goes into a {@link UtubotLinkEstimate} that is kept in the
 * preferences, so the next start knows the link before its first load. Read by {@link UtubotFilmDevice} for the stream choice.
 */
public final class UtubotLinkMeter {
    private static final String PREFS_NAME = "utubot_link";
    private static final String KEY_SAMPLES = "samples";
    /** A load shorter than this has no usable speed (the timer's resolution) */
    private static final long MIN_LOAD_MS = 200;

    /** The window is written at most this often; a process death loses at most this much of it */
    private static final long SAVE_EVERY_MS = 15_000;

    private static UtubotLinkEstimate sEstimate;
    private static long sLastSaveMs;

    private UtubotLinkMeter() {
    }

    /** Records a media load of {@code bytes} that took {@code durationMs}; ignored when it cannot tell a speed */
    public static synchronized void onLoad(@Nullable Context context, long bytes, long durationMs) {
        if (bytes <= 0 || durationMs < MIN_LOAD_MS) {
            return;
        }

        long now = System.currentTimeMillis();
        UtubotLinkEstimate estimate = estimate(context);
        estimate.add(now, bytes * 8_000L / durationMs);

        if (context != null && now - sLastSaveMs >= SAVE_EVERY_MS) {
            sLastSaveMs = now;
            prefs(context).edit().putString(KEY_SAMPLES, estimate.encode()).apply();
        }
    }

    /** The measured link speed in bits per second (0 until enough loads are in the window) */
    public static synchronized long measuredBitsPerS(@Nullable Context context) {
        return estimate(context).p20(System.currentTimeMillis());
    }

    /** The Wi-Fi link speed in Mbit/s as the radio reports it; 0 when not on a Wi-Fi network or unknown */
    public static long wifiLinkMbps(@Nullable Context context) {
        WifiInfo info = wifiInfo(context);

        return info == null ? 0 : info.getLinkSpeed();
    }

    /** The Wi-Fi band in GHz ("2.4" or "5"), or "" when not on Wi-Fi or the frequency is unknown */
    public static String wifiBand(@Nullable Context context) {
        WifiInfo info = wifiInfo(context);

        if (info == null || info.getFrequency() <= 0) {
            return "";
        }

        return info.getFrequency() < 3000 ? "2.4" : info.getFrequency() < 6000 ? "5" : "6";
    }

    /** The Wi-Fi signal strength in dBm (RSSI); 0 when not on Wi-Fi or unknown */
    public static int wifiRssi(@Nullable Context context) {
        WifiInfo info = wifiInfo(context);

        return info == null ? 0 : info.getRssi();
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

    private static UtubotLinkEstimate estimate(@Nullable Context context) {
        if (sEstimate != null) {
            return sEstimate;
        }

        if (context == null) {
            return UtubotLinkEstimate.decode(null);
        }

        sEstimate = UtubotLinkEstimate.decode(prefs(context).getString(KEY_SAMPLES, null));

        return sEstimate;
    }

    private static SharedPreferences prefs(Context context) {
        return context.getApplicationContext().getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE);
    }
}
