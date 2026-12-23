package com.liskovsoft.smartyoutubetv2.common.utubot;

/**
 * When the player's position is sent to the server: while playing at most every {@link #PLAYING_INTERVAL_MS}; a pause, a stop, a finish or
 * leaving the player always at once.
 */
public final class UtubotProgressSendPolicy {
    public static final long PLAYING_INTERVAL_MS = 20_000;

    public enum Reason { PLAYING, PAUSED, STOPPED, FINISHED, EXIT }

    private long mLastSentMs = Long.MIN_VALUE;

    /** True when a send is due now; a true answer counts as a send */
    public boolean sendNow(long nowMs, Reason reason) {
        boolean due = reason != Reason.PLAYING || mLastSentMs == Long.MIN_VALUE || nowMs - mLastSentMs >= PLAYING_INTERVAL_MS;

        if (due) {
            mLastSentMs = nowMs;
        }

        return due;
    }
}
