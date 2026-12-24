package com.liskovsoft.smartyoutubetv2.common.utubot;

import org.junit.Test;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;

public class UtubotLinkEstimateTest {
    private static final long MIN = 60_000L;

    @Test
    public void unknownUntilEnoughLoadsAreInTheWindow() {
        UtubotLinkEstimate estimate = new UtubotLinkEstimate();

        for (int i = 0; i < UtubotLinkEstimate.MIN_SAMPLES - 1; i++) {
            estimate.add(i, 30_000_000L);
        }

        assertEquals(0, estimate.p90(10));
    }

    @Test
    public void oneSlowSampleDoesNotLowerTheEstimate() {
        UtubotLinkEstimate estimate = new UtubotLinkEstimate();

        for (int i = 0; i < 9; i++) {
            estimate.add(i * 1000L, 40_000_000L);
        }

        estimate.add(10_000L, 2_000_000L);

        assertEquals(40_000_000L, estimate.p90(11_000L));
    }

    @Test
    public void fiveFastLoadsAndOneSlowOneDoNotPublishTheSlowSpeed() {
        UtubotLinkEstimate estimate = new UtubotLinkEstimate();

        for (int i = 0; i < 4; i++) {
            estimate.add(i * 1000L, 40_000_000L);
        }

        estimate.add(4_000L, 2_000_000L);

        assertEquals(0, estimate.p90(5_000L));

        estimate.add(5_000L, 40_000_000L);

        assertEquals(40_000_000L, estimate.p90(6_000L));
    }

    @Test
    public void decodeKeepsTheWindowOldestFirstWhateverTheStoredOrder() {
        UtubotLinkEstimate decoded = UtubotLinkEstimate.decode("2000,20000000;0,10000000;1000,30000000;0,0");

        assertEquals("0,10000000;1000,30000000;2000,20000000", decoded.encode());
    }

    @Test
    public void anOutOfOrderStoredSampleIsPrunedWithTheWindow() {
        UtubotLinkEstimate decoded = UtubotLinkEstimate.decode((30 * MIN) + ",50000000;" + (30 * MIN + 1) + ",50000000;"
                + (30 * MIN + 2) + ",50000000;" + (30 * MIN + 3) + ",50000000;" + (30 * MIN + 4) + ",50000000;" + (30 * MIN + 5) + ",50000000;"
                + "0,5000000");

        assertFalse(decoded.encode().startsWith("0,"));
        assertEquals(50_000_000L, decoded.p90(30 * MIN + 10_000L));
    }

    @Test
    public void theHighPercentileIsTakenOfTheWindow() {
        UtubotLinkEstimate estimate = new UtubotLinkEstimate();
        long[] speeds = {10, 20, 30, 40, 50, 60, 70, 80, 90, 100};

        for (int i = 0; i < speeds.length; i++) {
            estimate.add(i * 1000L, speeds[i] * 1_000_000L);
        }

        assertEquals(90_000_000L, estimate.p90(10_000L));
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

        assertEquals(50_000_000L, estimate.p90(30 * MIN + 10_000L));
    }

    @Test
    public void theWindowSurvivesAPreferenceRoundTrip() {
        UtubotLinkEstimate estimate = new UtubotLinkEstimate();

        for (int i = 0; i < 6; i++) {
            estimate.add(1_000L + i, 25_000_000L + i);
        }

        UtubotLinkEstimate decoded = UtubotLinkEstimate.decode(estimate.encode() + ";bad;7,x");

        assertEquals(estimate.p90(2_000L), decoded.p90(2_000L));
    }

    @Test
    public void nonPositiveSpeedsAreIgnored() {
        UtubotLinkEstimate estimate = new UtubotLinkEstimate();
        estimate.add(0, 0);
        estimate.add(0, -5);

        assertEquals("", estimate.encode());
    }

    @Test
    public void aMeasurementOnlyLowersTheLinkAfterARealStall() {
        assertEquals(100_800_000L, UtubotLinkEstimate.effective(12_000_000L, 144, 200_000_000L, false));
        assertEquals(12_000_000L, UtubotLinkEstimate.effective(12_000_000L, 144, 200_000_000L, true));
        assertEquals(100_800_000L, UtubotLinkEstimate.effective(0, 144, 200_000_000L, false));
        assertEquals(120_000_000L, UtubotLinkEstimate.effective(120_000_000L, 144, 200_000_000L, false));
        assertEquals(100_800_000L, UtubotLinkEstimate.effective(120_000_000L, 144, 200_000_000L, true));
        assertEquals(200_000_000L, UtubotLinkEstimate.effective(50_000_000L, 0, 200_000_000L, false));
        assertEquals(50_000_000L, UtubotLinkEstimate.effective(50_000_000L, 0, 200_000_000L, true));
        assertEquals(300_000_000L, UtubotLinkEstimate.effective(300_000_000L, 0, 200_000_000L, false));
        assertEquals(200_000_000L, UtubotLinkEstimate.effective(0, 0, 200_000_000L, false));
    }
}
