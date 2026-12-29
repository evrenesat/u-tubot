package com.liskovsoft.smartyoutubetv2.common.utubot.cache;

import android.content.Context;

import com.liskovsoft.smartyoutubetv2.common.R;

import java.util.Locale;

/** The words of the cache on the player's screens */
public final class FilmCacheText {
    private static final double MIB = 1024.0 * 1024.0;
    /** Under this a speed is not worth showing */
    private static final double MIN_SHOWN_BYTES_PER_SEC = 100 * 1024;

    private FilmCacheText() {
    }

    public static String speed(Context context, double bytesPerSec) {
        return context.getString(R.string.utubot_film_cache_speed_mb, bytesPerSec / MIB);
    }

    /** The line after the subtitle of the player's controls: "Cached 34 % · 18.0 MB/s", or what the wait is */
    public static String osd(Context context, FilmCacheSession.Status status) {
        if (status.waiting && status.waitSeconds > 0) {
            return context.getString(R.string.utubot_film_cache_status_waiting, FilmCacheEta.minutes(status.waitSeconds), status.cachedPercent);
        }

        if (status.speedBytesPerSec < MIN_SHOWN_BYTES_PER_SEC) {
            return context.getString(R.string.utubot_film_cache_status, status.cachedPercent);
        }

        return context.getString(R.string.utubot_film_cache_status_speed, status.cachedPercent, speed(context, status.speedBytesPerSec));
    }

    /** The volume's name from an app folder path ("/storage/0BA7-78B4/Android/data/..." gives "0BA7-78B4"), else the path */
    public static String volumeName(String path) {
        String[] parts = path.split("/");

        return parts.length > 2 && "storage".equals(parts[1]) ? parts[2] : path;
    }

    public static String formatBytes(long bytes) {
        if (bytes < 1024L * 1024L * 1024L) {
            return String.format(Locale.ROOT, "%.0f MB", bytes / MIB);
        }

        return String.format(Locale.ROOT, "%.1f GB", bytes / (MIB * 1024.0));
    }

    /** The share of reads answered by the cache: -1 when there were no reads yet */
    public static int hitPercent(long hitBytes, long upstreamBytes) {
        if (hitBytes <= 0 && upstreamBytes <= 0) {
            return -1;
        }

        long hit = Math.max(0, hitBytes);
        long upstream = Math.max(0, upstreamBytes);
        long total = hit + upstream;

        if (total <= 0) {
            return -1;
        }

        return (int) Math.min(100, hit * 100 / total);
    }
}
