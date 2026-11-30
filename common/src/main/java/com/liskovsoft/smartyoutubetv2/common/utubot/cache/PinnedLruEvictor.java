package com.liskovsoft.smartyoutubetv2.common.utubot.cache;

import com.google.android.exoplayer2.C;
import com.google.android.exoplayer2.upstream.cache.Cache;
import com.google.android.exoplayer2.upstream.cache.CacheEvictor;
import com.google.android.exoplayer2.upstream.cache.CacheSpan;

import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.TreeSet;
import java.util.function.LongSupplier;

/**
 * Least recently used eviction with a hard cap that can shrink (free space of the volume) and a guard: spans the guard protects (the
 * film that plays) are never removed. When only protected spans are left the cache stays over the cap; the downloader checks the cap
 * before it writes, so only the player's own buffer can go over.
 */
public final class PinnedLruEvictor implements CacheEvictor, Comparator<CacheSpan> {
    private final LongSupplier mMaxBytes;
    private final FilmCacheGuard mGuard;
    private final TreeSet<CacheSpan> mLeastRecentlyUsed = new TreeSet<>(this);
    private long mCurrentSize;
    private long mEvictions;
    private long mEvictedBytes;
    private long mBlocked;

    public PinnedLruEvictor(LongSupplier maxBytes, FilmCacheGuard guard) {
        mMaxBytes = maxBytes;
        mGuard = guard;
    }

    @Override
    public boolean requiresCacheSpanTouches() {
        return true;
    }

    @Override
    public void onCacheInitialized() {
        // spans arrive through onSpanAdded
    }

    @Override
    public synchronized void onStartFile(Cache cache, String key, long position, long length) {
        if (length != C.LENGTH_UNSET) {
            evict(cache, length);
        }
    }

    @Override
    public synchronized void onSpanAdded(Cache cache, CacheSpan span) {
        mLeastRecentlyUsed.add(span);
        mCurrentSize += span.length;
        evict(cache, 0);
    }

    @Override
    public synchronized void onSpanRemoved(Cache cache, CacheSpan span) {
        mLeastRecentlyUsed.remove(span);
        mCurrentSize -= span.length;
    }

    @Override
    public void onSpanTouched(Cache cache, CacheSpan oldSpan, CacheSpan newSpan) {
        onSpanRemoved(cache, oldSpan);
        onSpanAdded(cache, newSpan);
    }

    @Override
    public int compare(CacheSpan lhs, CacheSpan rhs) {
        long delta = lhs.lastTouchTimestamp - rhs.lastTouchTimestamp;

        if (delta == 0) {
            return lhs.compareTo(rhs);
        }

        return delta < 0 ? -1 : 1;
    }

    public synchronized long usedBytes() {
        return mCurrentSize;
    }

    public synchronized long evictions() {
        return mEvictions;
    }

    public synchronized long evictedBytes() {
        return mEvictedBytes;
    }

    /** Times the cap was over and only protected spans were left */
    public synchronized long blocked() {
        return mBlocked;
    }

    private void evict(Cache cache, long requiredSpace) {
        long max = mMaxBytes.getAsLong();

        if (mCurrentSize + requiredSpace <= max) {
            return;
        }

        List<CacheSpan> victims = new ArrayList<>();
        long freed = 0;

        for (CacheSpan span : mLeastRecentlyUsed) {
            if (mCurrentSize - freed + requiredSpace <= max) {
                break;
            }

            if (!mGuard.isProtected(span.key, span.position, span.length)) {
                victims.add(span);
                freed += span.length;
            }
        }

        for (CacheSpan victim : victims) {
            try {
                cache.removeSpan(victim);
                mEvictions++;
                mEvictedBytes += victim.length;
            } catch (Cache.CacheException e) {
                // the span stays; the next call tries again
            }
        }

        if (mCurrentSize + requiredSpace > max) {
            mBlocked++;
        }
    }
}
