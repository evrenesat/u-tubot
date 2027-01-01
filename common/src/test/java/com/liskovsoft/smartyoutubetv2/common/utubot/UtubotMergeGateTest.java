package com.liskovsoft.smartyoutubetv2.common.utubot;

import org.junit.After;
import org.junit.Test;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

public class UtubotMergeGateTest {
    @After
    public void tearDown() {
        UtubotMergeGate.onKeyDown(0);
    }

    @Test
    public void noKeyYetIsQuiet() {
        assertTrue(UtubotMergeGate.isQuiet(0, 10_000, false, false));
    }

    @Test
    public void aKeyInTheLastThreeSecondsHoldsTheMerge() {
        assertFalse(UtubotMergeGate.isQuiet(7_001, 10_000, false, false));
    }

    @Test
    public void aKeyThreeSecondsAgoIsQuiet() {
        assertTrue(UtubotMergeGate.isQuiet(7_000, 10_000, false, false));
    }

    @Test
    public void anOpenMenuHoldsTheMerge() {
        assertFalse(UtubotMergeGate.isQuiet(0, 10_000, true, false));
    }

    @Test
    public void aPausedScreenHoldsTheMerge() {
        assertFalse(UtubotMergeGate.isQuiet(0, 10_000, false, true));
    }

    @Test
    public void onKeyDownStoresTheKeyTime() {
        UtubotMergeGate.onKeyDown(4_321);
        assertEquals(4_321, UtubotMergeGate.lastKeyMs());
    }
}
