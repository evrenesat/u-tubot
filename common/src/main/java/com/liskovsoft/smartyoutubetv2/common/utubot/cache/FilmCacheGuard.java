package com.liskovsoft.smartyoutubetv2.common.utubot.cache;

import java.util.Collections;
import java.util.List;

/**
 * Which cached bytes the eviction must leave: those of the film that plays (the whole file when it fits, else what is ahead of the
 * playhead and the kept parts of the cut). Every other film is evicted least recently used first.
 */
public final class FilmCacheGuard {
    /** What stays behind the playhead when only the part ahead is kept */
    public static final long BACK_MARGIN_BYTES = 128L * 1024 * 1024;

    private static final class Protection {
        final String key;
        final boolean whole;
        final long fromByte;
        final List<long[]> kept;

        Protection(String key, boolean whole, long fromByte, List<long[]> kept) {
            this.key = key;
            this.whole = whole;
            this.fromByte = fromByte;
            this.kept = kept;
        }
    }

    private volatile Protection mProtection;

    /**
     * @param key the cache key of the film that plays
     * @param whole the whole file is kept
     * @param playheadByte the byte the playback is at; with {@code whole} false the bytes from a margin before it on are kept
     * @param keptBytes byte ranges [from, to) that stay whatever the playhead says (a cut's kept parts), or empty
     */
    public void pin(String key, boolean whole, long playheadByte, List<long[]> keptBytes) {
        mProtection = new Protection(key, whole, Math.max(0, playheadByte - BACK_MARGIN_BYTES), keptBytes == null ? Collections.emptyList() : keptBytes);
    }

    public void clear() {
        mProtection = null;
    }

    public boolean isProtected(String key, long position, long length) {
        Protection protection = mProtection;

        if (protection == null || !protection.key.equals(key)) {
            return false;
        }

        if (protection.whole || position + length > protection.fromByte) {
            return true;
        }

        for (long[] range : protection.kept) {
            if (position < range[1] && position + length > range[0]) {
                return true;
            }
        }

        return false;
    }
}
