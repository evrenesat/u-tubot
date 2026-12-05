package com.liskovsoft.smartyoutubetv2.common.utubot;

import org.junit.Test;

import static org.junit.Assert.assertEquals;

public class UtubotSidebarDwellTest {
    private static final long T0 = 1_000_000L;
    private static final int HOME = 1;
    private static final int SHORTS = 2;

    @Test
    public void aFocusCountsOnlyAfterTwoSecondsOfResting() {
        UtubotSidebarDwell dwell = new UtubotSidebarDwell();

        assertEquals(2_000, dwell.focused(HOME, T0, UtubotSidebarDwell.FOCUS_DWELL_MS));
        assertEquals(-1, dwell.due(T0 + 1_999));
        assertEquals(HOME, dwell.due(T0 + 2_000));
    }

    @Test
    public void aFocusThatMovesOnBeforeTheDwellCountsNothing() {
        UtubotSidebarDwell dwell = new UtubotSidebarDwell();

        dwell.focused(HOME, T0, UtubotSidebarDwell.FOCUS_DWELL_MS);
        dwell.focused(SHORTS, T0 + 500, UtubotSidebarDwell.FOCUS_DWELL_MS);

        assertEquals(-1, dwell.due(T0 + 1_000));
        assertEquals(-1, dwell.due(T0 + 2_499));
        assertEquals(SHORTS, dwell.due(T0 + 2_500));
    }

    @Test
    public void aRepeatedReportOfTheSameSectionDoesNotRestartTheClock() {
        UtubotSidebarDwell dwell = new UtubotSidebarDwell();

        dwell.focused(HOME, T0, UtubotSidebarDwell.FOCUS_DWELL_MS);
        assertEquals(500, dwell.focused(HOME, T0 + 1_500, UtubotSidebarDwell.FOCUS_DWELL_MS));

        assertEquals(HOME, dwell.due(T0 + 2_000));
    }

    @Test
    public void aSectionCountsOnceUntilFocusMovesAway() {
        UtubotSidebarDwell dwell = new UtubotSidebarDwell();

        dwell.focused(HOME, T0, UtubotSidebarDwell.FOCUS_DWELL_MS);
        assertEquals(HOME, dwell.due(T0 + 2_000));
        assertEquals(-1, dwell.due(T0 + 60_000));
        assertEquals(0, dwell.focused(HOME, T0 + 60_000, UtubotSidebarDwell.FOCUS_DWELL_MS));
        assertEquals(-1, dwell.due(T0 + 60_000));
    }

    @Test
    public void theStartSectionCountsAfterThirtySeconds() {
        UtubotSidebarDwell dwell = new UtubotSidebarDwell();

        assertEquals(30_000, dwell.focused(HOME, T0, UtubotSidebarDwell.START_DWELL_MS));
        assertEquals(-1, dwell.due(T0 + 2_000));
        assertEquals(-1, dwell.due(T0 + 29_999));
        assertEquals(HOME, dwell.due(T0 + 30_000));
    }

    @Test
    public void leavingTheSectionsCancelsTheCountOfTheSectionLeftBehind() {
        UtubotSidebarDwell dwell = new UtubotSidebarDwell();

        dwell.focused(HOME, T0, UtubotSidebarDwell.FOCUS_DWELL_MS);
        dwell.cancel();

        assertEquals(-1, dwell.due(T0 + 60_000));
    }

    @Test
    public void nothingIsDueBeforeAnyFocus() {
        assertEquals(-1, new UtubotSidebarDwell().due(T0));
    }
}
