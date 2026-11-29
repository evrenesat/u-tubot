package com.liskovsoft.smartyoutubetv2.common.utubot;

import androidx.annotation.Nullable;

import com.liskovsoft.sharedutils.mylogger.Log;

import java.io.IOException;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.ScheduledFuture;
import java.util.concurrent.TimeUnit;

/**
 * Keeps the Real-Debrid token and the stream add-on address (issue 276): the user sets them on the web app's Account page, the
 * server stores them encrypted, and this fetches them for the TV and writes them to the same private preferences the films
 * developer entry reads, so the films screen and the Real-Debrid client use them. It updates at most once a minute and never logs
 * the values.
 *
 * <p>The web app is the source of truth, but the TV entry (the films developer entry) stays the fallback: a value the server sends
 * empty never overwrites one the TV already holds, so a token entered only on the TV keeps working when the server has none. A
 * value the server sends is written as-is, so a change on the web app reaches the TV within a minute. The fetch runs on its own
 * background thread, bounded in time, so a slow or unreachable backend never blocks the UI.
 */
public final class UtubotServicesSync {
    public static final long SYNC_INTERVAL_MS = 60_000;
    /** The whole fetch is cancelled after this; a hanging backend must not pin the periodic thread */
    public static final int FETCH_TIMEOUT_MS = 30_000;

    private static final String TAG = "UtubotServicesSync";

    /**
     * One fetch of the caller's service secrets. The production fetcher opens a fresh client each time, so it always uses the
     * current backend and token; a fetch that fails throws, and the sync treats that like a missed tick.
     */
    @FunctionalInterface
    public interface Fetcher {
        ServiceSecrets fetch() throws IOException;
    }

    private final UtubotSettings mSettings;
    private final Fetcher mFetcher;
    private final long mIntervalMs;
    private final ScheduledExecutorService mExecutor = Executors.newSingleThreadScheduledExecutor(runnable -> {
        Thread thread = new Thread(runnable, "utubot-services-sync");
        thread.setDaemon(true);
        return thread;
    });
    @Nullable
    private ScheduledFuture<?> mFuture;

    public UtubotServicesSync(UtubotSettings settings, Fetcher fetcher) {
        this(settings, fetcher, SYNC_INTERVAL_MS);
    }

    UtubotServicesSync(UtubotSettings settings, Fetcher fetcher, long intervalMs) {
        mSettings = settings;
        mFetcher = fetcher;
        mIntervalMs = intervalMs;
    }

    /**
     * Starts the periodic fetch. Safe to call once; a second call before {@link #stop()} does nothing.
     */
    public synchronized void start() {
        if (mFuture != null) {
            return;
        }
        mFuture = mExecutor.scheduleAtFixedRate(this::tick, 0, mIntervalMs, TimeUnit.MILLISECONDS);
    }

    /**
     * Stops the periodic fetch. The daemon thread dies with the process, so nothing needs closing on exit.
     */
    public synchronized void stop() {
        ScheduledFuture<?> future = mFuture;
        mFuture = null;

        if (future != null) {
            future.cancel(false);
        }
    }

    /**
     * One periodic cycle: fetch and apply, or, on any failure, log only the kind of failure. The message is never logged because a
     * failed fetch can carry the add-on address or the token.
     */
    void tick() {
        try {
            fetchAndApply();
        } catch (Throwable error) {
            Log.d(TAG, "Service secrets sync failed: %s", error.getClass().getSimpleName());
        }
    }

    /**
     * One fetch and apply cycle, run on a background thread. Skipped while the device has no backend and token of its own, so an
     * unconfigured TV makes no call.
     */
    void fetchAndApply() throws IOException {
        if (mSettings.getUrl().isEmpty() || mSettings.getToken().isEmpty()) {
            return;
        }

        ServiceSecrets secrets = mFetcher.fetch();
        secrets.applyTo(mSettings);
    }
}
