package com.liskovsoft.smartyoutubetv2.common.utubot;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

/** The parser of the server's sync answer: the fields read as they are written, and when the TV may apply the answer */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotFilmSubtitleSyncTest {
    @Test
    public void theAnswerIsReadFieldByField() throws Exception {
        UtubotFilmSubtitleSync answer = UtubotFilmSubtitleSync.parse(
                "{\"state\":\"done\",\"reason\":\"\",\"message\":\"Shifted +2.4 s\",\"verdict\":\"shift\",\"offset_ms\":2400,\"scale\":1.008,\"confidence\":\"high\"}");

        assertEquals("done", answer.state);
        assertEquals("", answer.reason);
        assertEquals("Shifted +2.4 s", answer.message);
        assertEquals("shift", answer.verdict);
        assertEquals(2400, answer.offsetMs);
        assertEquals(1.008, answer.scale, 0.0);
        assertEquals("high", answer.confidence);
        assertTrue(answer.isFinished());
        assertTrue(answer.applies());
    }

    /** A running job and a failure both read; only done with a shift and high confidence applies */
    @Test
    public void onlyADoneShiftWithHighConfidenceApplies() throws Exception {
        UtubotFilmSubtitleSync waiting = UtubotFilmSubtitleSync.parse("{\"state\":\"waiting\"}");

        assertFalse(waiting.isFinished());
        assertFalse(waiting.applies());
        assertEquals("", waiting.message);
        assertEquals(1, waiting.scale, 0.0);

        UtubotFilmSubtitleSync failed = UtubotFilmSubtitleSync.parse(
                "{\"state\":\"failed\",\"reason\":\"no_audio\",\"message\":\"The film has no audio to listen to\"}");

        assertTrue(failed.isFinished());
        assertFalse(failed.applies());
        assertEquals("no_audio", failed.reason);
        assertEquals("The film has no audio to listen to", failed.message);

        UtubotFilmSubtitleSync unsure = UtubotFilmSubtitleSync.parse(
                "{\"state\":\"done\",\"verdict\":\"uncertain\",\"confidence\":\"low\",\"message\":\"Not sure\"}");

        assertTrue(unsure.isFinished());
        assertFalse(unsure.applies()); // not a shift, and not high confidence

        UtubotFilmSubtitleSync shiftLow = UtubotFilmSubtitleSync.parse(
                "{\"state\":\"done\",\"verdict\":\"shift\",\"confidence\":\"low\",\"offset_ms\":2400}");

        assertFalse(shiftLow.applies()); // a shift the server is not sure of is not applied
        assertFalse(shiftLow.asks());

        UtubotFilmSubtitleSync shiftMedium = UtubotFilmSubtitleSync.parse(
                "{\"state\":\"done\",\"verdict\":\"shift\",\"confidence\":\"medium\",\"offset_ms\":2400}");

        assertFalse(shiftMedium.applies()); // nor one it is only fairly sure of: the viewer is asked
        assertTrue(shiftMedium.asks());
    }

    /** The client's own give-up is not a server answer and never applies */
    @Test
    public void theGiveUpIsTheClientsOwn() {
        UtubotFilmSubtitleSync gaveUp = UtubotFilmSubtitleSync.gaveUp();

        assertEquals(UtubotFilmSubtitleSync.STATE_TIMEOUT, gaveUp.state);
        assertFalse(gaveUp.applies());
    }
}