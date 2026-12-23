package com.liskovsoft.smartyoutubetv2.common.utubot.cache;

import androidx.annotation.Nullable;

/**
 * Decides when the cache line of the player's controls is pushed: only when its words change, and at most once per
 * {@link #MIN_INTERVAL_MS}, since every push rebinds the controls row (title included). A change held back is pushed on a later
 * tick, since the shown text does not move until it is pushed.
 */
public final class FilmCacheStatusPush {
    public static final long MIN_INTERVAL_MS = 5_000;

    @Nullable
    private String mShown;
    private long mShownAtMs;
    private boolean mPushed;

    /** True when the text must be pushed now; the text becomes the shown one */
    public boolean push(@Nullable String text, long nowMs) {
        if (mPushed && equal(text, mShown)) {
            return false;
        }

        if (mPushed && nowMs - mShownAtMs < MIN_INTERVAL_MS) {
            return false;
        }

        mPushed = true;
        mShown = text;
        mShownAtMs = nowMs;

        return true;
    }

    /** Forgets the shown text, so the next push goes through (a new source) */
    public void reset() {
        mPushed = false;
        mShown = null;
    }

    private static boolean equal(@Nullable String a, @Nullable String b) {
        return a == null ? b == null : a.equals(b);
    }
}
