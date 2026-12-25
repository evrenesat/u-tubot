package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.media.MediaMetadataRetriever;

import androidx.annotation.Nullable;

import java.util.HashMap;
import java.util.concurrent.Callable;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;

/**
 * The running time of one release's file, for a cut asked before the film plays. A cut is built for a length and applies only to a stream
 * within a few seconds of it, so the catalogue's rounded runtime (or the length of another release of the title) is not good enough:
 * the order is the length the player saw for this very release, then the file's own header, then the catalogue.
 */
public final class UtubotStreamLength {
    private static final long PROBE_TIMEOUT_MS = 15_000;

    /** Reads the length of a file by its address; 0 when it cannot */
    public interface Probe {
        long durationMs(String url);
    }

    private UtubotStreamLength() {
    }

    /**
     * @param known     the length the player saw for this release, 0 when it never played
     * @param catalogue the runtime the catalogue lists for the title, 0 when unknown
     */
    public static long resolve(long known, String url, long catalogue, Probe probe) {
        if (known > 0) {
            return known;
        }

        long probed = probe == null ? 0 : probe.durationMs(url);

        return probed > 0 ? probed : Math.max(0, catalogue);
    }

    /**
     * The file's header, read by the platform; bounded in time, 0 on any failure. The platform's own HTTP stack ignores the Real-Debrid
     * proxy, so with a proxy set it never opens the address (0, and the catalogue runtime is used): one direct request is enough for
     * Real-Debrid to see a second IP address.
     */
    public static Probe platformProbe() {
        return url -> {
            if (UtubotRdProxy.current().isSet()) {
                return 0;
            }

            ExecutorService pool = Executors.newSingleThreadExecutor();
            Callable<Long> read = () -> {
                MediaMetadataRetriever retriever = new MediaMetadataRetriever();

                try {
                    retriever.setDataSource(url, new HashMap<>());
                    String value = retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION);

                    return value == null ? 0L : Long.parseLong(value);
                } finally {
                    retriever.release();
                }
            };
            Future<Long> future = pool.submit(read);

            try {
                Long value = future.get(PROBE_TIMEOUT_MS, TimeUnit.MILLISECONDS);

                return value == null ? 0 : value;
            } catch (Exception e) {
                future.cancel(true);
                return 0;
            } finally {
                pool.shutdownNow();
            }
        };
    }

    /** Remembers the length the player saw for a release, by the backend's id of it */
    public static final class Known {
        private static final String PREFS = "utubot_film_lengths";
        private final android.content.SharedPreferences mPrefs;

        public Known(android.content.Context context) {
            mPrefs = context.getApplicationContext().getSharedPreferences(PREFS, android.content.Context.MODE_PRIVATE);
        }

        public void save(@Nullable String videoId, long durationMs) {
            if (videoId != null && durationMs > 0) {
                mPrefs.edit().putLong(videoId, durationMs).apply();
            }
        }

        public long get(@Nullable String videoId) {
            return videoId == null ? 0 : mPrefs.getLong(videoId, 0);
        }
    }
}
