package com.liskovsoft.smartyoutubetv2.common.exoplayer.other;

import org.junit.After;
import org.junit.Before;
import org.junit.Test;

import static com.liskovsoft.smartyoutubetv2.common.exoplayer.other.LoadBudget.MIB;
import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertTrue;

public class FilmBufferPlanTest {
    @Before
    public void resetPlan() {
        FilmBufferPlan.setLevel(FilmBufferPlan.Level.AUTO);
        FilmBufferPlan.setFilmBitsPerS(0);
    }

    @After
    public void resetPlanAfter() {
        resetPlan();
    }

    @Test
    public void theAutoValuesArePinnedForAFewBitratesAndCaps() {
        assertEquals(230686, FilmBufferPlan.targetMs(4_800_000L, 132 * MIB));
        assertEquals(20_000, FilmBufferPlan.startMs(4_800_000L, 132 * MIB, false));
        assertEquals(15_000, FilmBufferPlan.startMs(4_800_000L, 132 * MIB, true));

        assertEquals(214748, FilmBufferPlan.targetMs(5_000_000L, 128 * MIB));
        assertEquals(20_000, FilmBufferPlan.startMs(5_000_000L, 128 * MIB, false));
        assertEquals(15_000, FilmBufferPlan.startMs(5_000_000L, 128 * MIB, true));

        assertEquals(53687, FilmBufferPlan.targetMs(20_000_000L, 128 * MIB));
        assertEquals(20_000, FilmBufferPlan.startMs(20_000_000L, 128 * MIB, false));
        assertEquals(15_000, FilmBufferPlan.startMs(20_000_000L, 128 * MIB, true));

        assertEquals(30_000, FilmBufferPlan.targetMs(60_000_000L, 128 * MIB));
        assertEquals(16105, FilmBufferPlan.startMs(60_000_000L, 128 * MIB, false));
        assertEquals(15_000, FilmBufferPlan.startMs(60_000_000L, 128 * MIB, true));

        assertEquals(30_000, FilmBufferPlan.targetMs(80_000_000L, 128 * MIB));
        assertEquals(12078, FilmBufferPlan.startMs(80_000_000L, 128 * MIB, false));
        assertEquals(12078, FilmBufferPlan.startMs(80_000_000L, 128 * MIB, true));
    }

    @Test
    public void theTargetIsWhatTheCapHoldsAtTheBitrate() {
        long cap = 132 * MIB;

        assertEquals((int) (cap * 8_000L / 4_800_000L), FilmBufferPlan.targetMs(4_800_000L, cap));
    }

    @Test
    public void aLowBitrateTargetIsCappedAtTenMinutes() {
        assertEquals(10 * 60_000, FilmBufferPlan.targetMs(100_000L, 1024 * MIB));
    }

    @Test
    public void aHighBitrateTargetIsNeverBelowTheOldMediumTarget() {
        assertEquals(FilmBufferPlan.DEFAULT_TARGET_MS, FilmBufferPlan.targetMs(400_000_000L, 4 * MIB));
        assertEquals(FilmBufferPlan.DEFAULT_TARGET_MS, FilmBufferPlan.targetMs(53_687_091L, 128 * MIB));
    }

    @Test
    public void aStartThresholdNeverWaitsPastWhatTheCapHoldsWithMargin() {
        long cap = 128 * MIB;
        long capHoldMs = cap * 8_000L / 60_000_000L;
        int startMs = FilmBufferPlan.startMs(60_000_000L, cap, false);

        assertEquals((int) (capHoldMs * FilmBufferPlan.CAP_HOLD_SHARE_PERCENT / 100), startMs);
        assertTrue("cap holds less than 20 s", startMs < FilmBufferPlan.MIN_BUFFER_MS);

        long rebufferCapHoldMs = cap * 8_000L / 80_000_000L;
        int rebufferMs = FilmBufferPlan.startMs(80_000_000L, cap, true);

        assertEquals((int) (rebufferCapHoldMs * FilmBufferPlan.CAP_HOLD_SHARE_PERCENT / 100), rebufferMs);
        assertTrue("cap holds less than 15 s", rebufferMs < FilmBufferPlan.AFTER_REBUFFER_MS);
    }

    @Test
    public void aCapThatHoldsTheThresholdKeepsTwentyAndFifteenSeconds() {
        long cap = 128 * MIB;

        assertEquals(FilmBufferPlan.MIN_BUFFER_MS, FilmBufferPlan.startMs(30_000_000L, cap, false));
        assertEquals(FilmBufferPlan.AFTER_REBUFFER_MS, FilmBufferPlan.startMs(30_000_000L, cap, true));
        assertEquals(FilmBufferPlan.MIN_BUFFER_MS, FilmBufferPlan.startMs(0, cap, false));
        assertEquals(FilmBufferPlan.AFTER_REBUFFER_MS, FilmBufferPlan.startMs(0, cap, true));
    }

    @Test
    public void anUnknownBitrateKeepsTheOldMediumTarget() {
        assertEquals(FilmBufferPlan.DEFAULT_TARGET_MS, FilmBufferPlan.targetMs(0, 132 * MIB));
        assertEquals(FilmBufferPlan.DEFAULT_TARGET_MS, FilmBufferPlan.targetMs(4_800_000L, 0));
    }

    @Test
    public void eachLevelSizesTheStartAndTargetAndTheCapStillWins() {
        long cap = 128 * MIB;
        long[] bitrates = {5_000_000L, 20_000_000L, 60_000_000L};

        for (long bitsPerS : bitrates) {
            int autoTarget = targetAt(FilmBufferPlan.Level.AUTO, bitsPerS, cap);
            int highTarget = targetAt(FilmBufferPlan.Level.HIGH, bitsPerS, cap);
            int highestTarget = targetAt(FilmBufferPlan.Level.HIGHEST, bitsPerS, cap);

            assertTrue("target order at " + bitsPerS, autoTarget <= highTarget);
            assertTrue("target order at " + bitsPerS, highTarget <= highestTarget);
            assertTrue("target stays within the maximum", highestTarget <= FilmBufferPlan.MAX_TARGET_MS);

            for (FilmBufferPlan.Level level : FilmBufferPlan.Level.values()) {
                FilmBufferPlan.setLevel(level);
                int floor = floorOf(level);
                int threshold = thresholdOf(level);
                int rebufferThreshold = (int) Math.round(threshold * FilmBufferPlan.AFTER_REBUFFER_MS / (double) FilmBufferPlan.MIN_BUFFER_MS);
                long capHoldMs = cap * 8_000L / bitsPerS;
                int withMarginMs = (int) (capHoldMs * FilmBufferPlan.CAP_HOLD_SHARE_PERCENT / 100);
                int expectedTarget = (int) Math.max(floor, Math.min(FilmBufferPlan.MAX_TARGET_MS, capHoldMs));
                int expectedStart = Math.min(threshold, withMarginMs);
                int expectedRebufferStart = Math.min(rebufferThreshold, withMarginMs);

                assertEquals("target on " + level + " at " + bitsPerS, expectedTarget, FilmBufferPlan.targetMs(bitsPerS, cap));
                assertEquals("start on " + level + " at " + bitsPerS, expectedStart, FilmBufferPlan.startMs(bitsPerS, cap, false));
                assertEquals("rebuffer start on " + level + " at " + bitsPerS, expectedRebufferStart, FilmBufferPlan.startMs(bitsPerS, cap, true));
                assertTrue("start never waits past the cap hold", FilmBufferPlan.startMs(bitsPerS, cap, false) <= withMarginMs);
                assertTrue("rebuffer start never waits past the cap hold", FilmBufferPlan.startMs(bitsPerS, cap, true) <= withMarginMs);

                int autoStart = startAt(FilmBufferPlan.Level.AUTO, bitsPerS, cap, false);
                int highStart = startAt(FilmBufferPlan.Level.HIGH, bitsPerS, cap, false);
                int highestStart = startAt(FilmBufferPlan.Level.HIGHEST, bitsPerS, cap, false);
                assertTrue("start order at " + bitsPerS, autoStart <= highStart);
                assertTrue("start order at " + bitsPerS, highStart <= highestStart);

                int autoRebufferStart = startAt(FilmBufferPlan.Level.AUTO, bitsPerS, cap, true);
                int highRebufferStart = startAt(FilmBufferPlan.Level.HIGH, bitsPerS, cap, true);
                int highestRebufferStart = startAt(FilmBufferPlan.Level.HIGHEST, bitsPerS, cap, true);
                assertTrue("rebuffer start order at " + bitsPerS, autoRebufferStart <= highRebufferStart);
                assertTrue("rebuffer start order at " + bitsPerS, highRebufferStart <= highestRebufferStart);
            }
        }
    }

    @Test
    public void aSixtyMbitFilmStillStartsAtTheCapHoldOnHighest() {
        long cap = 128 * MIB;
        long capHoldMs = cap * 8_000L / 60_000_000L;
        int withMarginMs = (int) (capHoldMs * FilmBufferPlan.CAP_HOLD_SHARE_PERCENT / 100);

        FilmBufferPlan.setLevel(FilmBufferPlan.Level.HIGHEST);
        try {
            assertEquals(withMarginMs, FilmBufferPlan.startMs(60_000_000L, cap, false));
            assertTrue("the cap hold wins over the 60 s threshold", FilmBufferPlan.startMs(60_000_000L, cap, false) < FilmBufferPlan.HIGHEST_START_MS);
            assertEquals(withMarginMs, FilmBufferPlan.startMs(60_000_000L, cap, true));
        } finally {
            FilmBufferPlan.setLevel(FilmBufferPlan.Level.AUTO);
        }
    }

    @Test
    public void anUnknownBitrateFallsBackToTheLevelFloor() {
        FilmBufferPlan.setLevel(FilmBufferPlan.Level.HIGH);
        try {
            assertEquals(FilmBufferPlan.HIGH_TARGET_MS, FilmBufferPlan.targetMs(0, 132 * MIB));
            assertEquals(FilmBufferPlan.HIGH_START_MS, FilmBufferPlan.startMs(0, 132 * MIB, false));
            assertEquals(30_000, FilmBufferPlan.startMs(0, 132 * MIB, true));
        } finally {
            FilmBufferPlan.setLevel(FilmBufferPlan.Level.AUTO);
        }

        FilmBufferPlan.setLevel(FilmBufferPlan.Level.HIGHEST);
        try {
            assertEquals(FilmBufferPlan.HIGHEST_TARGET_MS, FilmBufferPlan.targetMs(4_800_000L, 0));
            assertEquals(FilmBufferPlan.HIGHEST_START_MS, FilmBufferPlan.startMs(4_800_000L, 0, false));
            assertEquals(45_000, FilmBufferPlan.startMs(4_800_000L, 0, true));
        } finally {
            FilmBufferPlan.setLevel(FilmBufferPlan.Level.AUTO);
        }
    }

    private static int targetAt(FilmBufferPlan.Level level, long bitsPerS, long cap) {
        FilmBufferPlan.setLevel(level);
        return FilmBufferPlan.targetMs(bitsPerS, cap);
    }

    private static int startAt(FilmBufferPlan.Level level, long bitsPerS, long cap, boolean rebuffering) {
        FilmBufferPlan.setLevel(level);
        return FilmBufferPlan.startMs(bitsPerS, cap, rebuffering);
    }

    private static int floorOf(FilmBufferPlan.Level level) {
        switch (level) {
            case HIGH:
                return FilmBufferPlan.HIGH_TARGET_MS;
            case HIGHEST:
                return FilmBufferPlan.HIGHEST_TARGET_MS;
            default:
                return FilmBufferPlan.DEFAULT_TARGET_MS;
        }
    }

    private static int thresholdOf(FilmBufferPlan.Level level) {
        switch (level) {
            case HIGH:
                return FilmBufferPlan.HIGH_START_MS;
            case HIGHEST:
                return FilmBufferPlan.HIGHEST_START_MS;
            default:
                return FilmBufferPlan.MIN_BUFFER_MS;
        }
    }
}
