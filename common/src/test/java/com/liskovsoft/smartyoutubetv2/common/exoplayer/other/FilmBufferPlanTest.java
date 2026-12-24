package com.liskovsoft.smartyoutubetv2.common.exoplayer.other;

import org.junit.Test;

import static com.liskovsoft.smartyoutubetv2.common.exoplayer.other.LoadBudget.MIB;
import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertTrue;

public class FilmBufferPlanTest {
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
}
