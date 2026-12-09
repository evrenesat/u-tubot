package com.liskovsoft.smartyoutubetv2.common.utubot;

import org.junit.Test;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNull;

public class UtubotFilmSkipReasonTest {
    @Test
    public void theAutoEntryIsSkipped() {
        assertEquals("auto entry", UtubotFilmSubtitlesController.skipReason(true, "2"));
    }

    @Test
    public void internetAndHqCaptionTracksAreSkippedWithTheirOwnReason() {
        assertEquals("internet subtitle", UtubotFilmSubtitlesController.skipReason(false, UtubotFilmSubtitles.TRACK_PREFIX + "x"));
        assertEquals("hq captions", UtubotFilmSubtitlesController.skipReason(false, UtubotCaptions.TRACK_ID_PREFIX + "vid:en"));
    }

    @Test
    public void theFilesOwnTracksAreKept() {
        assertNull(UtubotFilmSubtitlesController.skipReason(false, "2"));
        assertEquals("no id", UtubotFilmSubtitlesController.skipReason(false, null));
    }
}
