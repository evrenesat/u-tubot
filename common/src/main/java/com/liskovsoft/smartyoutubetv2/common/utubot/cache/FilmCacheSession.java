package com.liskovsoft.smartyoutubetv2.common.utubot.cache;

import android.net.Uri;

import androidx.annotation.Nullable;

import com.google.android.exoplayer2.upstream.DataSource;
import com.google.android.exoplayer2.upstream.DataSpec;
import com.google.android.exoplayer2.upstream.FileDataSource;
import com.google.android.exoplayer2.upstream.HttpDataSource;
import com.google.android.exoplayer2.upstream.cache.CacheDataSink;
import com.google.android.exoplayer2.upstream.cache.CacheDataSource;
import com.google.android.exoplayer2.upstream.cache.CacheSpan;
import com.google.android.exoplayer2.upstream.cache.CacheUtil;
import com.liskovsoft.sharedutils.mylogger.Log;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmPlay;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotPlayerLog;

import java.io.IOException;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * The cache of one film that plays: the data source factory the player reads through, and the downloader that fetches the file
 * ahead of the playback into the cache. The player's thread feeds it the position and the buffer once a second
 * ({@link #update}); the downloader takes the link only while the buffer is healthy (see {@link FilmCacheGate}).
 */
public final class FilmCacheSession {
    private static final String TAG = FilmCacheSession.class.getSimpleName();
    /** Fetched in one go: a span of the cache, and the unit the downloader gives way to the player in */
    public static final long CHUNK_BYTES = 16L * 1024 * 1024;
    /** A move of the playhead longer than a second of play is a seek */
    private static final long SEEK_MS = 10_000;
    private static final long IDLE_SLEEP_MS = 400;
    private static final long DONE_SLEEP_MS = 2_000;
    private static final int MAX_LINK_ERRORS = 5;
    private static final int MAX_REFRESHES_PER_STREAK = 3;
    private static final int[] EXPIRED_LINK_CODES = {403, 404, 410};
    private static final long MAX_BACKOFF_MS = 30_000;
    private static final long LOG_EVERY_MS = 30_000;
    private static final Pattern CONTENT_RANGE_TOTAL = Pattern.compile("/(\\d+)\\s*$");

    /** Asks the add-on for a fresh link of the same release when the current one expires */
    public interface LinkRefresher {
        @Nullable
        String freshUrl() throws IOException;
    }

    /** What the player's screens show */
    public static final class Status {
        /** Of what is to be played: the file, or the kept parts of a cut */
        public final int cachedPercent;
        public final double speedBytesPerSec;
        /** Seconds before the rest plays smoothly: 0 now, {@link FilmCacheEta#UNKNOWN} when the speed is not known yet */
        public final long waitSeconds;
        public final boolean downloading;
        public final boolean waiting;

        Status(int cachedPercent, double speedBytesPerSec, long waitSeconds, boolean downloading, boolean waiting) {
            this.cachedPercent = cachedPercent;
            this.speedBytesPerSec = speedBytesPerSec;
            this.waitSeconds = waitSeconds;
            this.downloading = downloading;
            this.waiting = waiting;
        }
    }

    private final FilmCache mOwner;
    private final FilmCache.State mState;
    private final UtubotFilmPlay mFilm;
    private final DataSource.Factory mUpstream;
    private final FilmCacheKey mKeys;
    @Nullable
    private final LinkRefresher mRefresher;
    private final FilmCacheGate mGate = new FilmCacheGate();
    private final AtomicBoolean mAbort = new AtomicBoolean();
    private volatile String mUrl;
    private volatile long mPositionMs;
    private volatile long mDurationMs;
    private volatile long mBufferedMs;
    private volatile boolean mGateOpen;
    private volatile boolean mWaiting;
    private volatile boolean mClosed;
    private volatile boolean mComplete;
    private volatile long mSizeBytes;
    private volatile List<long[]> mKeptMs;
    private Thread mThread;
    private long mTouchedAtMs = -1;
    private long mLastLogMs;
    private long mLastHitBytes;
    private long mLastPlayerBytes;
    private long mLastEvictions;
    private long mLastEvictedBytes;
    private int mRefreshTries;

    FilmCacheSession(FilmCache owner, FilmCache.State state, UtubotFilmPlay film, DataSource.Factory upstream,
                     @Nullable LinkRefresher refresher) {
        mOwner = owner;
        mState = state;
        mFilm = film;
        mUpstream = upstream;
        mKeys = new FilmCacheKey(film.videoId());
        mUrl = film.streamUrl;
        mRefresher = refresher;
        mSizeBytes = film.sizeBytes;
    }

    public String releaseId() {
        return mFilm.videoId();
    }

    public String key() {
        return mKeys.key();
    }

    /** The factory of the player's source: reads the cache first, the stream for what is missing, and never writes */
    DataSource.Factory playerFactory() {
        CacheDataSource.EventListener listener = new CacheDataSource.EventListener() {
            @Override
            public void onCachedBytesRead(long cacheSizeBytes, long cachedBytesRead) {
                mOwner.onHitBytes(cachedBytesRead);
            }

            @Override
            public void onCacheIgnored(int reason) {
                UtubotPlayerLog.event("film.cache.ignored", "reason=" + reason);
            }
        };

        return () -> {
            DataSource cached = new CacheDataSource(mState.cache, new FilmCacheCounting(mUpstream.createDataSource(), mOwner::onPlayerUpstream),
                    new FileDataSource(), null, CacheDataSource.FLAG_IGNORE_CACHE_ON_ERROR, listener, mKeys);
            DataSource fallback = new FilmCacheCounting(mUpstream.createDataSource(), mOwner::onPlayerUpstream);

            return new FilmCacheDataSource(cached, fallback, mOwner.health());
        };
    }

    public void setKeptMs(@Nullable List<long[]> keptMs) {
        mKeptMs = keptMs == null || keptMs.isEmpty() ? null : new ArrayList<>(keptMs);
        mAbort.set(true);
        touch(); // a cut build or change is a use of the film
    }

    /** Marks every cached span of the film as used now: the least recently used film is the one evicted first */
    void touch() {
        mOwner.background(() -> {
            if (mClosed) {
                return;
            }

            for (CacheSpan span : new ArrayList<>(mState.cache.getCachedSpans(mKeys.key()))) {
                try {
                    CacheSpan touched = mState.cache.startReadWriteNonBlocking(mKeys.key(), span.position); // touches a cached span

                    if (touched != null && !touched.isCached) {
                        mState.cache.releaseHoleSpan(touched); // evicted meanwhile: nothing to lock
                    }
                } catch (com.google.android.exoplayer2.upstream.cache.Cache.CacheException e) {
                    return;
                }
            }
        });
    }

    /** "Wait and play": the downloader has the link until {@link #stopWaiting} */
    public void startWaiting() {
        mWaiting = true;
    }

    public void stopWaiting() {
        mWaiting = false;
    }

    public boolean isWaiting() {
        return mWaiting;
    }

    /**
     * Called by the player's thread about once a second
     *
     * @param bufferedMs the end of what the player has buffered, as a position in the film
     */
    public void update(long positionMs, long durationMs, long bufferedMs, boolean playWhenReady) {
        if (mClosed) {
            return;
        }

        if (mTouchedAtMs >= 0 && Math.abs(positionMs - mPositionMs) > SEEK_MS) {
            touch(); // a seek is a use
        }

        if (mTouchedAtMs < 0) {
            mTouchedAtMs = 0;
            touch(); // a play is a use
        }

        mPositionMs = positionMs;
        mDurationMs = durationMs > 0 ? durationMs : mFilm.releaseDurationMs();
        mBufferedMs = Math.max(positionMs, bufferedMs);
        long aheadMs = mBufferedMs - positionMs;
        boolean atEnd = mDurationMs > 0 && mBufferedMs >= mDurationMs - 1_000;
        boolean open = mGate.isOpen(playWhenReady, mWaiting, aheadMs, atEnd);

        if (mGateOpen && !open) {
            mAbort.set(true); // the chunk in flight stops, what it fetched stays
        }

        mGateOpen = open;
        pin();
        startDownloader();
    }

    /** The numbers for the screens and the log; cheap enough for a tick of a second or two */
    public Status status() {
        long size = mSizeBytes;
        long duration = mDurationMs;
        double speed = mOwner.speed().bytesPerSecond(System.currentTimeMillis());

        if (size <= 0 || duration <= 0 || mClosed) {
            return new Status(0, speed, FilmCacheEta.UNKNOWN, false, mWaiting);
        }

        List<long[]> planned = FilmCacheOrder.order(size, duration, mPositionMs, mKeptMs, false);
        long total = FilmCacheOrder.total(planned);
        long cached = 0;

        for (long[] range : planned) {
            cached += cachedIn(range[0], range[1]);
        }

        int percent = total <= 0 ? 0 : (int) Math.min(100, cached * 100 / total);
        List<long[]> ahead = FilmCacheOrder.ahead(size, duration, mPositionMs, mKeptMs);
        long remaining = FilmCacheOrder.total(ahead);
        long wait = FilmCacheEta.waitSeconds(remaining, aheadCachedBytes(ahead, size, duration), speed, FilmCacheEta.bitrate(size, duration));

        return new Status(percent, speed, wait, mGateOpen && !mComplete, mWaiting);
    }

    /** The detail of the player log's cache line, at most every 30 s (null in between) */
    @Nullable
    public String logLine(long nowMs) {
        if (nowMs - mLastLogMs < LOG_EVERY_MS) {
            return null;
        }

        mLastLogMs = nowMs;
        Status status = status();
        long hit = mOwner.hitBytes();
        long up = mOwner.playerUpstreamBytes();
        long hitDelta = hit - mLastHitBytes;
        long upDelta = up - mLastPlayerBytes;
        mLastHitBytes = hit;
        mLastPlayerBytes = up;
        PinnedLruEvictor evictor = mState.evictor;
        long evictions = evictor.evictions();
        long evictedBytes = evictor.evictedBytes();
        String line = String.format(Locale.ROOT, "cachedPct=%d hitPct=%d speedMBs=%.1f downloadedMb=%d usedMb=%d capMb=%d evictions=%d evictedMb=%d blocked=%d wait=%d gate=%s%s",
                status.cachedPercent, hitDelta + upDelta == 0 ? 0 : hitDelta * 100 / (hitDelta + upDelta), status.speedBytesPerSec / (1024 * 1024),
                mOwner.downloadedBytes() >> 20, evictor.usedBytes() >> 20, mState.capBytes >> 20, evictions - mLastEvictions,
                (evictedBytes - mLastEvictedBytes) >> 20, evictor.blocked(), status.waitSeconds, mGateOpen, mComplete ? " complete" : "");
        mLastEvictions = evictions;
        mLastEvictedBytes = evictedBytes;

        return line;
    }

    public void close() {
        mClosed = true;
        mAbort.set(true);
        mOwner.guard().clear();
        Thread thread = mThread;

        if (thread != null) {
            thread.interrupt();
        }
    }

    // region downloader

    private void pin() {
        long size = mSizeBytes;
        long duration = mDurationMs;

        if (size <= 0 || duration <= 0) {
            return;
        }

        List<long[]> kept = mKeptMs == null ? null : FilmCacheOrder.keptBytes(size, duration, mKeptMs);
        boolean whole = FilmCacheLimits.fitsWhole(size, mOwner.effectiveCap(mState));
        mOwner.guard().pin(mKeys.key(), whole, FilmCacheOrder.byteAt(size, duration, mPositionMs), kept);
    }

    private synchronized void startDownloader() {
        if (mThread != null || mClosed || mDurationMs <= 0) {
            return;
        }

        mThread = new Thread(this::download, "utubot-film-cache-dl");
        mThread.setDaemon(true);
        mThread.setPriority(Thread.MIN_PRIORITY);
        mThread.start();
    }

    private void download() {
        probeSize();
        byte[] buffer = new byte[CacheUtil.DEFAULT_BUFFER_SIZE_BYTES];
        int errors = 0;
        mRefreshTries = 0;
        UtubotPlayerLog.event("film.cache.start", "sizeMb=" + mSizeBytes / (1024 * 1024));

        while (!mClosed && !mState.broken) {
            try {
                if (!mGateOpen || mSizeBytes <= 0 || mDurationMs <= 0) {
                    Thread.sleep(IDLE_SLEEP_MS);
                    continue;
                }

                long[] hole = firstHole(plan());

                if (hole == null) {
                    if (!mComplete) {
                        mComplete = true;
                        UtubotPlayerLog.event("film.cache.complete", "downloadedMb=" + mOwner.downloadedBytes() / (1024 * 1024));
                    }

                    Thread.sleep(DONE_SLEEP_MS);
                    continue;
                }

                mComplete = false;
                long length = Math.min(CHUNK_BYTES, hole[1] - hole[0]);

                if (!hasRoom(length)) {
                    Thread.sleep(DONE_SLEEP_MS);
                    continue;
                }

                mAbort.set(false);
                fetch(hole[0], length, buffer);
                errors = 0;
                mRefreshTries = 0;
            } catch (InterruptedException e) {
                if (mClosed) {
                    break;
                }
                // the gate closed or the plan changed: look again
            } catch (IOException e) {
                if (mClosed) {
                    break;
                }

                if (!mOwner.check(e)) {
                    break;
                }

                int tries = mRefreshTries;

                if (mayRefresh(e, mRefresher != null, tries)) {
                    mRefreshTries = tries + 1;
                    String fresh = null;

                    try {
                        fresh = mRefresher.freshUrl();
                    } catch (IOException | RuntimeException refreshError) {
                        fresh = null;
                    }

                    if (fresh != null && !fresh.isEmpty() && !fresh.equals(mUrl)) {
                        mUrl = fresh;
                        UtubotPlayerLog.event("film.cache.link.refreshed", "n=" + (tries + 1));
                        continue;
                    }
                }

                errors++;

                boolean linkProblem = e instanceof HttpDataSource.InvalidResponseCodeException;
                UtubotPlayerLog.event("film.cache.error", e.getClass().getSimpleName() + (linkProblem ? " " + ((HttpDataSource.InvalidResponseCodeException) e).responseCode : "") + " n=" + errors);

                if (errors >= MAX_LINK_ERRORS) {
                    Log.e(TAG, "The film download stopped after %s errors", errors);
                    break;
                }

                sleepQuietly(Math.min(MAX_BACKOFF_MS, 1_000L << errors));
            } catch (RuntimeException e) {
                Log.e(TAG, "The film download failed: %s", e.getMessage());
                UtubotPlayerLog.event("film.cache.error", e.getClass().getSimpleName());
                break;
            }
        }
    }

    private void fetch(long position, long length, byte[] buffer) throws IOException, InterruptedException {
        DataSource upstream = new FilmCacheCounting(mUpstream.createDataSource(), mOwner::onDownloaded);
        CacheDataSource source = new CacheDataSource(mState.cache, upstream, new FileDataSource(),
                new CacheDataSink(mState.cache, CHUNK_BYTES), 0, null, mKeys);

        try {
            CacheUtil.cache(new DataSpec(Uri.parse(mUrl), position, length, mKeys.key()), mState.cache, mKeys, source, buffer, null, 0, null, mAbort, false);
        } finally {
            try {
                source.close();
            } catch (IOException e) {
                // the chunk is over
            }
        }
    }

    /** The true size of the file (the add-on's is read from a name) and, for a stream that says nothing, the add-on's */
    private void probeSize() {
        DataSource source = mUpstream.createDataSource();

        try {
            long opened = source.open(new DataSpec(Uri.parse(mUrl), 0, 1, mKeys.key()));
            long total = totalFrom(source.getResponseHeaders());

            if (total > 0) {
                mSizeBytes = total;
            } else if (opened > 1) {
                mSizeBytes = opened;
            }
        } catch (IOException e) {
            Log.e(TAG, "The film size was not read: %s", e.getMessage());
        } finally {
            try {
                source.close();
            } catch (IOException e) {
                // nothing to release
            }
        }
    }

    /** An HTTP answer that means the signed link expired */
    static boolean isExpiredLink(IOException e) {
        if (!(e instanceof HttpDataSource.InvalidResponseCodeException)) {
            return false;
        }

        int code = ((HttpDataSource.InvalidResponseCodeException) e).responseCode;

        for (int expired : EXPIRED_LINK_CODES) {
            if (code == expired) {
                return true;
            }
        }

        return false;
    }

    /** Whether an error should ask for a fresh link before it counts as a failed chunk */
    static boolean mayRefresh(IOException e, boolean haveRefresher, int triedInStreak) {
        return haveRefresher && triedInStreak < MAX_REFRESHES_PER_STREAK && isExpiredLink(e);
    }

    static long totalFrom(@Nullable Map<String, List<String>> headers) {
        if (headers == null) {
            return -1;
        }

        for (Map.Entry<String, List<String>> entry : headers.entrySet()) {
            if (entry.getKey() != null && entry.getKey().equalsIgnoreCase("Content-Range") && !entry.getValue().isEmpty()) {
                Matcher matcher = CONTENT_RANGE_TOTAL.matcher(entry.getValue().get(0));

                if (matcher.find()) {
                    return Long.parseLong(matcher.group(1));
                }
            }
        }

        return -1;
    }

    /** The ranges to fetch, in order, from where the player's buffer ends; only a window when the whole file does not fit */
    private List<long[]> plan() {
        long size = mSizeBytes;
        long origin = Math.max(mPositionMs, mBufferedMs);
        long cap = mOwner.effectiveCap(mState);
        boolean fits = FilmCacheLimits.fitsWhole(size, cap);
        List<long[]> ranges = FilmCacheOrder.order(size, mDurationMs, origin, mKeptMs, fits);

        return fits ? ranges : FilmCacheOrder.truncate(ranges, Math.max(CHUNK_BYTES, FilmCacheLimits.windowBytes(cap)));
    }

    /** What is already cached of the film that must stay: the chunk fits next to it, the other films give way */
    private boolean hasRoom(long chunkBytes) {
        long protectedBytes = 0;

        for (CacheSpan span : mState.cache.getCachedSpans(mKeys.key())) {
            protectedBytes += span.length;
        }

        return protectedBytes + chunkBytes <= mOwner.effectiveCap(mState);
    }

    @Nullable
    private long[] firstHole(List<long[]> ranges) {
        for (long[] range : ranges) {
            long position = range[0];

            while (position < range[1]) {
                long length = mState.cache.getCachedLength(mKeys.key(), position, range[1] - position);

                if (length > 0) {
                    position += length;
                    continue;
                }

                long hole = length == 0 || -length == Long.MAX_VALUE ? range[1] - position : Math.min(-length, range[1] - position);

                return new long[]{position, position + hole};
            }
        }

        return null;
    }

    // endregion

    // region measures

    private long cachedIn(long from, long to) {
        long total = 0;
        long position = from;

        while (position < to) {
            long length = mState.cache.getCachedLength(mKeys.key(), position, to - position);

            if (length > 0) {
                total += length;
                position += length;
            } else if (length == 0 || -length == Long.MAX_VALUE) {
                break;
            } else {
                position += -length;
            }
        }

        return total;
    }

    private long cachedRun(long from, long to) {
        long position = from;

        while (position < to) {
            long length = mState.cache.getCachedLength(mKeys.key(), position, to - position);

            if (length <= 0) {
                break;
            }

            position += length;
        }

        return position - from;
    }

    /** What plays smoothly from the playhead on: the player's own buffer and the cached run after it, range after range */
    private long aheadCachedBytes(List<long[]> ahead, long size, long duration) {
        long total = 0;
        boolean first = true;

        for (long[] range : ahead) {
            long length = range[1] - range[0];
            long run = cachedRun(range[0], range[1]);

            if (first) {
                long buffered = Math.min(length, Math.max(0, FilmCacheOrder.byteAt(size, duration, mBufferedMs) - range[0]));
                run = Math.max(run, buffered + cachedRun(range[0] + buffered, range[1]));
                first = false;
            }

            total += run;

            if (run < length) {
                break;
            }
        }

        return total;
    }

    // endregion

    private static void sleepQuietly(long ms) {
        try {
            Thread.sleep(ms);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        }
    }
}
