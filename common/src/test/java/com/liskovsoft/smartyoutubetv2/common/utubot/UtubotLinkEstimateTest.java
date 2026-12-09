package com.liskovsoft.smartyoutubetv2.common.utubot;

import org.junit.Test;

import static org.junit.Assert.assertEquals;

public class UtubotLinkEstimateTest {
    private static final long MIN = 60_000L;

    @Test
    public void unknownUntilEnoughLoadsAreInTheWindow() {
        UtubotLinkEstimate estimate = new UtubotLinkEstimate();

        for (int i = 0; i < UtubotLinkEstimate.MIN_SAMPLES - 1; i++) {
            estimate.add(i, 30_000_000L);
        }

        assertEquals(0, estimate.p20(10));
    }

    @Test
    public void oneSlowSampleDoesNotLowerTheEstimate() {
        UtubotLinkEstimate estimate = new UtubotLinkEstimate();

        for (int i = 0; i < 9; i++) {
            estimate.add(i * 1000L, 40_000_000L);
        }

        estimate.add(10_000L, 2_000_000L);

        assertEquals(40_000_000L, estimate.p20(11_000L));
    }

    @Test
    public void theTwentiethPercentileIsTakenOfTheWindow() {
        UtubotLinkEstimate estimate = new UtubotLinkEstimate();
        long[] speeds = {10, 20, 30, 40, 50, 60, 70, 80, 90, 100};

        for (int i = 0; i < speeds.length; i++) {
            estimate.add(i * 1000L, speeds[i] * 1_000_000L);
        }

        assertEquals(20_000_000L, estimate.p20(10_000L));
    }

    @Test
    public void samplesOlderThanTwentyMinutesAreForgotten() {
        UtubotLinkEstimate estimate = new UtubotLinkEstimate();

        for (int i = 0; i < 6; i++) {
            estimate.add(i * 1000L, 5_000_000L);
        }

        for (int i = 0; i < 6; i++) {
            estimate.add(30 * MIN + i * 1000L, 50_000_000L);
        }

        assertEquals(50_000_000L, estimate.p20(30 * MIN + 10_000L));
    }

    @Test
    public void theWindowSurvivesAPreferenceRoundTrip() {
        UtubotLinkEstimate estimate = new UtubotLinkEstimate();

        for (int i = 0; i < 6; i++) {
            estimate.add(1_000L + i, 25_000_000L + i);
        }

        UtubotLinkEstimate decoded = UtubotLinkEstimate.decode(estimate.encode() + ";bad;7,x");

        assertEquals(estimate.p20(2_000L), decoded.p20(2_000L));
    }

    @Test
    public void nonPositiveSpeedsAreIgnored() {
        UtubotLinkEstimate estimate = new UtubotLinkEstimate();
        estimate.add(0, 0);
        estimate.add(0, -5);

        assertEquals("", estimate.encode());
    }
}
