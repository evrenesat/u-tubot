package com.liskovsoft.smartyoutubetv2.common.utubot;

import org.junit.Test;

import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

public class UtubotSilenceGateTest {
    private static final float LOUD = 1000f;
    private static final float QUIET = 1f;
    private static final int CHUNK_MS = 100;

    @Test
    public void endsAfterSilenceFollowingSpeech() {
        UtubotSilenceGate gate = new UtubotSilenceGate();

        assertFalse(gate.onChunk(LOUD, CHUNK_MS));

        for (int ms = CHUNK_MS; ms < UtubotSilenceGate.END_SILENCE_MS; ms += CHUNK_MS) {
            assertFalse(gate.onChunk(QUIET, CHUNK_MS));
        }

        assertTrue(gate.onChunk(QUIET, CHUNK_MS));
    }

    @Test
    public void speechResetsTheSilenceClock() {
        UtubotSilenceGate gate = new UtubotSilenceGate();
        gate.onChunk(LOUD, CHUNK_MS);

        for (int ms = 0; ms < UtubotSilenceGate.END_SILENCE_MS - CHUNK_MS; ms += CHUNK_MS) {
            gate.onChunk(QUIET, CHUNK_MS);
        }

        assertFalse(gate.onChunk(LOUD, CHUNK_MS));
        assertFalse(gate.onChunk(QUIET, CHUNK_MS));
    }

    @Test
    public void endsWhenNothingIsSaidAtAll() {
        UtubotSilenceGate gate = new UtubotSilenceGate();
        boolean stopped = false;

        for (int ms = 0; ms < UtubotSilenceGate.NO_SPEECH_MS && !stopped; ms += CHUNK_MS) {
            stopped = gate.onChunk(QUIET, CHUNK_MS);
        }

        assertTrue(stopped);
    }

    @Test
    public void aDescriptionWaitsFourSecondsOfSilenceAndASearchDoesNot() {
        UtubotSilenceGate search = new UtubotSilenceGate();
        UtubotSilenceGate describe = new UtubotSilenceGate(UtubotSilenceGate.DESCRIBE_END_SILENCE_MS);
        search.onChunk(LOUD, CHUNK_MS);
        describe.onChunk(LOUD, CHUNK_MS);
        boolean searchEnded = false;

        for (int ms = CHUNK_MS; ms < UtubotSilenceGate.DESCRIBE_END_SILENCE_MS; ms += CHUNK_MS) {
            searchEnded |= search.onChunk(QUIET, CHUNK_MS);
            assertFalse("a description is not cut off at " + ms + " ms", describe.onChunk(QUIET, CHUNK_MS));
        }

        assertTrue(searchEnded);
        assertTrue(describe.onChunk(QUIET, CHUNK_MS));
    }
}
