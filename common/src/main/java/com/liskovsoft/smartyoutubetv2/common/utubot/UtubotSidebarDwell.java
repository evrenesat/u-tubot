package com.liskovsoft.smartyoutubetv2.common.utubot;

/**
 * When a reported sidebar focus counts as a use (UTB-859). A focus report only starts the clock: the section counts once the focus
 * has rested on it for the dwell (2 s, or 30 s for the section that opens by itself). Moving on before that counts nothing, and a
 * repeated report of the section that is already focused doesn't restart the clock. Pure: the clock is passed in.
 */
public final class UtubotSidebarDwell {
    public static final long FOCUS_DWELL_MS = 2_000;
    public static final long START_DWELL_MS = 30_000;

    private int mSectionId = -1;
    private long mSinceMs;
    private long mDwellMs;
    private boolean mCounted;

    /**
     * A focus was reported for the section
     *
     * @return the milliseconds until the section may count, 0 when it has counted already or can count now
     */
    public long focused(int sectionId, long nowMs, long dwellMs) {
        if (sectionId != mSectionId) {
            mSectionId = sectionId;
            mSinceMs = nowMs;
            mDwellMs = dwellMs;
            mCounted = false;
        }

        return Math.max(0, mSinceMs + mDwellMs - nowMs);
    }

    /**
     * The focus left the sections (More, Less, the account item): the section left behind counts no use
     */
    public void cancel() {
        mSectionId = -1;
        mCounted = false;
    }

    /**
     * The section whose focus has rested long enough, once. -1 when none.
     */
    public int due(long nowMs) {
        if (mSectionId == -1 || mCounted || nowMs - mSinceMs < mDwellMs) {
            return -1;
        }

        mCounted = true;
        return mSectionId;
    }
}
