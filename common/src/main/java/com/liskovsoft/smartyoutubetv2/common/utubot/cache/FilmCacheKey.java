package com.liskovsoft.smartyoutubetv2.common.utubot.cache;

import com.google.android.exoplayer2.upstream.DataSpec;
import com.google.android.exoplayer2.upstream.cache.CacheKeyFactory;

/**
 * A cached range belongs to a release and a byte range, never to an address: a Real-Debrid link changes for the same file (expiry,
 * another host), so the key is the release's id and plays, seeks, cut changes and rebuilds all find the same bytes.
 */
public final class FilmCacheKey implements CacheKeyFactory {
    private static final String PREFIX = "film:";
    private final String mKey;

    public FilmCacheKey(String releaseId) {
        mKey = of(releaseId);
    }

    public static String of(String releaseId) {
        return PREFIX + releaseId;
    }

    public String key() {
        return mKey;
    }

    @Override
    public String buildCacheKey(DataSpec dataSpec) {
        return mKey;
    }

    @Override
    public int maxDownloadParallelSegments() {
        return 1;
    }
}
