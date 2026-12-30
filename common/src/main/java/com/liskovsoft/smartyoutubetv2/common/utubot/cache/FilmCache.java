package com.liskovsoft.smartyoutubetv2.common.utubot.cache;

import android.annotation.SuppressLint;
import android.content.Context;
import android.os.Environment;

import androidx.annotation.Nullable;

import com.google.android.exoplayer2.upstream.DataSource;
import com.google.android.exoplayer2.upstream.cache.SimpleCache;
import com.liskovsoft.sharedutils.mylogger.Log;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmPlay;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotPlayerLog;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotRdRefusal;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotSettings;

import java.io.File;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicLong;

/**
 * The disk cache of films: one {@link SimpleCache} in the app's folder of a removable volume (a USB stick or an SD card), else the
 * internal storage with a smaller cap. A film is read through the cache (cache first, the stream for what is missing; the player
 * never writes, so the downloader can) and a {@link FilmCacheSession} downloads it ahead in the background. The cache never stops a
 * playback: when the volume goes away the reads fall back to the stream.
 */
public final class FilmCache {
    private static final String TAG = FilmCache.class.getSimpleName();
    private static final long READY_WAIT_MS = 2_000;
    @SuppressLint("StaticFieldLeak")
    private static FilmCache sInstance;

    /** The open cache and where it is */
    static final class State {
        final SimpleCache cache;
        final PinnedLruEvictor evictor;
        final FilmCacheStorage.Location location;
        final long capBytes;
        final int settingGb;
        volatile boolean broken;

        State(SimpleCache cache, PinnedLruEvictor evictor, FilmCacheStorage.Location location, long capBytes, int settingGb) {
            this.settingGb = settingGb;
            this.cache = cache;
            this.evictor = evictor;
            this.location = location;
            this.capBytes = capBytes;
        }
    }

    private final Context mContext;
    private final FilmCacheGuard mGuard = new FilmCacheGuard();
    private final FilmCacheSpeed mSpeed = new FilmCacheSpeed();
    private final AtomicLong mHitBytes = new AtomicLong();
    private final AtomicLong mPlayerUpstreamBytes = new AtomicLong();
    private final AtomicLong mDownloadedBytes = new AtomicLong();
    private final ExecutorService mWorker = Executors.newSingleThreadExecutor(runnable -> {
        Thread thread = new Thread(runnable, "utubot-film-cache-init");
        thread.setDaemon(true);
        return thread;
    });
    private volatile State mState;
    private volatile FilmCacheSession mSession;
    /** The kept parts of the cut that is applied to this release; a reload of the stream opens a new session that must know them */
    private volatile String mCutRelease;
    private volatile List<long[]> mCutKeptMs;

    private final FilmCacheDataSource.Health mHealth = new FilmCacheDataSource.Health() {
        @Override
        public boolean isUsable() {
            State state = mState;

            return state != null && !state.broken;
        }

        @Override
        public boolean checkAfterFailure(java.io.IOException error) {
            return check(error);
        }
    };

    private FilmCache(Context context) {
        mContext = context.getApplicationContext();
    }

    public static synchronized FilmCache instance(Context context) {
        if (sInstance == null) {
            sInstance = new FilmCache(context);
        }

        return sInstance;
    }

    /** Opens the cache on a background thread, so the first film does not wait for the index of a big cache */
    public Future<?> prepare() {
        return mWorker.submit(this::ensureState);
    }

    /**
     * The data source factory of a film: cache first, then the stream. Null when the cache is off or not ready (the film then plays
     * from the stream as before). Starts the session of the film.
     */
    @Nullable
    public DataSource.Factory open(UtubotFilmPlay film, DataSource.Factory upstream) {
        return open(film, upstream, null);
    }

    /**
     * As {@link #open(UtubotFilmPlay, DataSource.Factory)}, with a refresher that asks the add-on for a fresh link of the same
     * release when the stream link expires during the download.
     */
    @Nullable
    public DataSource.Factory open(UtubotFilmPlay film, DataSource.Factory upstream, @Nullable FilmCacheSession.LinkRefresher refresher) {
        closeSession();

        // The add-on's clip of a refused request is not the film: caching it would hold a 150 KB notice under the release's key
        UtubotRdRefusal.Reason refusal = UtubotRdRefusal.of(film.streamUrl);

        if (refusal != null) {
            UtubotPlayerLog.event("film.cache.refused", refusal.word());
            return null;
        }

        if (!UtubotSettings.instance(mContext).isFilmCacheEnabled()) {
            return null;
        }

        try {
            prepare().get(READY_WAIT_MS, TimeUnit.MILLISECONDS);
        } catch (Exception e) {
            Log.e(TAG, "The film cache was not ready in time: %s", e.getMessage());
            return null;
        }

        State state = mState;

        if (state == null || state.broken) {
            return null;
        }

        FilmCacheSession session = new FilmCacheSession(this, state, film, upstream, refresher);

        if (film.videoId().equals(mCutRelease)) {
            session.setKeptMs(mCutKeptMs);
        }

        mSession = session;

        return session.playerFactory();
    }

    @Nullable
    public FilmCacheSession session() {
        return mSession;
    }

    public void closeSession() {
        FilmCacheSession session = mSession;
        mSession = null;

        if (session != null) {
            session.close();
        }
    }

    /** The kept parts of the cut that is applied to the film that plays (in ms), or null when there is none */
    public static void onCut(@Nullable String videoId, @Nullable List<long[]> keptMs) {
        FilmCache cache = sInstance;

        if (cache == null || videoId == null) {
            return;
        }

        cache.mCutRelease = keptMs == null ? null : videoId;
        cache.mCutKeptMs = keptMs;
        FilmCacheSession session = cache.mSession;

        if (session != null && session.releaseId().equals(videoId)) {
            session.setKeptMs(keptMs);
        }
    }

    /** What the settings page shows */
    public Usage usage() {
        State state = mState;

        if (state == null) {
            FilmCacheStorage.Location location = FilmCacheStorage.choose(mContext);
            return new Usage(location.removable, location.dir.getParentFile().getPath(), 0,
                    location.removable ? FilmCacheLimits.removableCapBytes(UtubotSettings.instance(mContext).getFilmCacheGb(), volumeTotal(location)) : FilmCacheLimits.internalCapBytes(location.dir.getParentFile().getUsableSpace()), false);
        }

        return new Usage(state.location.removable, state.location.dir.getParentFile().getPath(), state.evictor.usedBytes(), state.capBytes, !state.broken);
    }

    /** The share of reads answered by the cache since the app started: -1 when there were no reads yet */
    public int hitPercent() {
        return FilmCacheText.hitPercent(mHitBytes.get(), mPlayerUpstreamBytes.get());
    }

    /** Deletes every cached film that does not play now */
    public void clear() {
        closeSession();
        State state = mState;

        if (state == null) {
            return;
        }

        for (String key : new java.util.ArrayList<>(state.cache.getKeys())) {
            for (com.google.android.exoplayer2.upstream.cache.CacheSpan span : new java.util.ArrayList<>(state.cache.getCachedSpans(key))) {
                state.cache.removeSpan(span);
            }
        }
    }

    public static final class Usage {
        public final boolean removable;
        public final String path;
        public final long usedBytes;
        public final long capBytes;
        public final boolean available;

        Usage(boolean removable, String path, long usedBytes, long capBytes, boolean available) {
            this.removable = removable;
            this.path = path;
            this.usedBytes = usedBytes;
            this.capBytes = capBytes;
            this.available = available;
        }
    }

    // region internals

    FilmCacheGuard guard() {
        return mGuard;
    }

    FilmCacheSpeed speed() {
        return mSpeed;
    }

    FilmCacheDataSource.Health health() {
        return mHealth;
    }

    void onHitBytes(long bytes) {
        mHitBytes.addAndGet(bytes);
    }

    void onPlayerUpstream(long bytes) {
        mPlayerUpstreamBytes.addAndGet(bytes);
        mSpeed.record(bytes, System.currentTimeMillis());
    }

    void onDownloaded(long bytes) {
        mDownloadedBytes.addAndGet(bytes);
        mSpeed.record(bytes, System.currentTimeMillis());
    }

    long hitBytes() {
        return mHitBytes.get();
    }

    long playerUpstreamBytes() {
        return mPlayerUpstreamBytes.get();
    }

    long downloadedBytes() {
        return mDownloadedBytes.get();
    }

    boolean check(java.io.IOException error) {
        State state = mState;

        if (state == null) {
            return false;
        }

        boolean ok = volumeOk(state);

        if (!ok && !state.broken) {
            state.broken = true;
            Log.e(TAG, "The film cache volume is gone: %s", error.getMessage());
            UtubotPlayerLog.event("film.cache.broken", state.location.removable ? "removable volume gone" : "internal folder gone");
        }

        return ok;
    }

    private static boolean volumeOk(State state) {
        File dir = state.location.dir;

        if (!dir.isDirectory() || !dir.canWrite()) {
            return false;
        }

        if (!state.location.removable) {
            return true;
        }

        try {
            return Environment.MEDIA_MOUNTED.equals(Environment.getExternalStorageState(dir));
        } catch (IllegalArgumentException e) {
            return false;
        }
    }

    /** The cache is where the settings and the volumes say it is: opens it, or opens it again after a change */
    private synchronized void ensureState() {
        UtubotSettings settings = UtubotSettings.instance(mContext);
        State state = mState;

        if (!settings.isFilmCacheEnabled()) {
            release(state);
            return;
        }

        FilmCacheStorage.Location location = FilmCacheStorage.choose(mContext);
        int gb = settings.getFilmCacheGb();

        // the internal cap follows the free space of the day it was opened: it is not reopened for every change of free space
        if (state != null && !state.broken && state.location.equals(location) && (!location.removable || state.settingGb == gb) && volumeOk(state)) {
            return;
        }

        long cap = location.removable ? FilmCacheLimits.removableCapBytes(gb, volumeTotal(location)) : FilmCacheLimits.internalCapBytes(internalFreeBytes(location, state));

        release(state);

        try {
            if (!location.dir.isDirectory() && !location.dir.mkdirs()) {
                throw new java.io.IOException("cannot create " + location.dir);
            }

            State[] holder = new State[1];
            PinnedLruEvictor evictor = new PinnedLruEvictor(() -> maxBytes(holder[0]), mGuard);
            holder[0] = new State(new SimpleCache(location.dir, evictor), evictor, location, cap, gb);
            mState = holder[0];
            UtubotPlayerLog.event("film.cache.open", (location.removable ? "removable" : "internal") + " capGb=" + cap / FilmCacheLimits.GIB);
        } catch (Throwable e) {
            Log.e(TAG, "The film cache did not open: %s", e.getMessage());
            UtubotPlayerLog.event("film.cache.open.failed", e.getClass().getSimpleName());
            mState = null;
        }
    }

    private static long volumeTotal(FilmCacheStorage.Location location) {
        File parent = location.dir.getParentFile();

        return parent != null ? parent.getTotalSpace() : 0;
    }

    /** What the internal volume could give the cache: its free space and what the cache holds now */
    private static long internalFreeBytes(FilmCacheStorage.Location location, @Nullable State state) {
        File parent = location.dir.getParentFile();

        return (parent != null ? parent.getUsableSpace() : 0) + (state != null ? state.evictor.usedBytes() : 0);
    }

    /** Runs a job that must not hold the player's thread */
    void background(Runnable job) {
        mWorker.execute(job);
    }

    private static long maxBytes(@Nullable State state) {
        if (state == null) {
            return Long.MAX_VALUE;
        }

        File dir = state.location.dir;

        if (!dir.exists()) {
            return state.capBytes;
        }

        return FilmCacheLimits.effectiveCap(state.capBytes, state.evictor.usedBytes(), dir.getUsableSpace(), FilmCacheLimits.MIN_FREE_BYTES);
    }

    private void release(@Nullable State state) {
        if (state == null) {
            return;
        }

        closeSession();
        mState = null;

        try {
            state.cache.release();
        } catch (Throwable e) {
            Log.e(TAG, "The film cache did not close cleanly: %s", e.getMessage());
        }
    }

    long effectiveCap(State state) {
        return maxBytes(state);
    }

    // endregion
}
