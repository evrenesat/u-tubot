package com.liskovsoft.smartyoutubetv2.common.utubot;

public class UtubotMergeGate {
    public static final long QUIET_MS = 3_000;
    public static final long RETRY_MS = 1_000;

    private static volatile long sLastKeyMs;

    public static void onKeyDown(long nowMs) {
        sLastKeyMs = nowMs;
    }

    public static long lastKeyMs() {
        return sLastKeyMs;
    }

    public static boolean isQuiet(long lastKeyMs, long nowMs, boolean menuOpen, boolean paused) {
        return !menuOpen && !paused && (lastKeyMs <= 0 || nowMs - lastKeyMs >= QUIET_MS);
    }
}
