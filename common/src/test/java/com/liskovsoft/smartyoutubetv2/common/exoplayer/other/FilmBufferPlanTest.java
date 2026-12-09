package com.liskovsoft.smartyoutubetv2.common.exoplayer.other;

import org.junit.Test;

import static com.liskovsoft.smartyoutubetv2.common.exoplayer.other.LoadBudget.MIB;
import static org.junit.Assert.assertEquals;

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
    public void aHighBitrateTargetIsNeverBelowTheMinimum() {
        assertEquals(FilmBufferPlan.MIN_BUFFER_MS, FilmBufferPlan.targetMs(400_000_000L, 4 * MIB));
    }

    @Test
    public void anUnknownBitrateKeepsTheOldMediumTarget() {
        assertEquals(FilmBufferPlan.DEFAULT_TARGET_MS, FilmBufferPlan.targetMs(0, 132 * MIB));
        assertEquals(FilmBufferPlan.DEFAULT_TARGET_MS, FilmBufferPlan.targetMs(4_800_000L, 0));
    }
}
