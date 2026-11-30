package com.liskovsoft.smartyoutubetv2.common.utubot;

import org.junit.Test;

import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

/** The TV announces a film once per process, and only with the switch on */
public class UtubotAutoCutsTest {
    @Test
    public void aFilmIsAnnouncedOnce() {
        assertTrue(UtubotAutoCuts.shouldAsk(true, false, "tt-once"));
        assertFalse(UtubotAutoCuts.shouldAsk(true, false, "tt-once"));
    }

    @Test
    public void aFailedCallIsTriedAgainTheNextTimeTheDetailsOpen() {
        assertTrue(UtubotAutoCuts.shouldAsk(true, false, "tt-retry"));
        UtubotAutoCuts.forget("tt-retry");
        assertTrue(UtubotAutoCuts.shouldAsk(true, false, "tt-retry"));
    }

    @Test
    public void theSwitchOffAnnouncesNothingAndKeepsTheTitleFreeForLater() {
        assertFalse(UtubotAutoCuts.shouldAsk(false, false, "tt-off"));
        assertTrue(UtubotAutoCuts.shouldAsk(true, false, "tt-off"));
    }

    @Test
    public void aSeriesIsNeverAnnounced() {
        assertFalse(UtubotAutoCuts.shouldAsk(true, true, "tt-series"));
    }

    @Test
    public void aMissingTitleIsNotAnnounced() {
        assertFalse(UtubotAutoCuts.shouldAsk(true, false, null));
    }
}
