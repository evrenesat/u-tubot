package com.liskovsoft.smartyoutubetv2.common.utubot;

import org.junit.Test;

import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

/** The microphone is released on every way out of the recording loop. */
public class AudioCaptureTest {
    private static final short LOUD = 3000;
    private static final int MAX_MS = 1000;

    private static class FakeSource implements AudioCapture.Source {
        final AtomicInteger releases = new AtomicInteger();
        final boolean opens;
        final int failAfterReads;
        final boolean throwOnRead;
        final Runnable onRead;
        int reads;

        FakeSource(boolean opens, int failAfterReads, boolean throwOnRead, Runnable onRead) {
            this.opens = opens;
            this.failAfterReads = failAfterReads;
            this.throwOnRead = throwOnRead;
            this.onRead = onRead;
        }

        @Override
        public boolean open() {
            return opens;
        }

        @Override
        public int read(short[] buffer, int length) {
            reads++;
            onRead.run();

            if (throwOnRead) {
                throw new IllegalStateException("recorder died");
            }

            if (failAfterReads >= 0 && reads > failAfterReads) {
                return -1;
            }

            java.util.Arrays.fill(buffer, 0, length, LOUD);
            return length;
        }

        @Override
        public void release() {
            releases.incrementAndGet();
        }
    }

    private static final class Outcome implements UtubotSpeechInput.Capture.Result {
        final AtomicReference<short[]> pcm = new AtomicReference<>();
        final AtomicReference<String> error = new AtomicReference<>();
        final AtomicInteger levels = new AtomicInteger();
        final AtomicInteger lastElapsedMs = new AtomicInteger();

        @Override
        public void onProgress(String message) {
        }

        @Override
        public void onPcm(short[] value, int sampleRate, int channels) {
            pcm.set(value);
        }

        @Override
        public void onText(String text) {
        }

        @Override
        public void onError(String message) {
            error.set(message);
        }

        @Override
        public void onLevel(float rms, int elapsedMs) {
            levels.incrementAndGet();
            lastElapsedMs.set(elapsedMs);
        }
    }

    @Test
    public void releasesAtTheMaximumDuration() {
        FakeSource source = new FakeSource(true, -1, false, () -> { });
        Outcome outcome = new Outcome();

        new AudioCapture(() -> source).record(MAX_MS, outcome);

        assertEquals(1, source.releases.get());
        assertNotNull(outcome.pcm.get());
        assertEquals(AudioCapture.SAMPLE_RATE * MAX_MS / 1000, outcome.pcm.get().length);
    }

    @Test
    public void releasesWhenStopped() {
        AudioCapture[] holder = new AudioCapture[1];
        FakeSource source = new FakeSource(true, -1, false, () -> holder[0].stop());
        holder[0] = new AudioCapture(() -> source);
        Outcome outcome = new Outcome();

        holder[0].record(MAX_MS, outcome);

        assertEquals(1, source.releases.get());
        assertEquals(1, source.reads);
        assertNotNull("what was heard is kept", outcome.pcm.get());
    }

    @Test
    public void releasesWhenCancelledAndReportsNothing() {
        AudioCapture[] holder = new AudioCapture[1];
        FakeSource source = new FakeSource(true, -1, false, () -> holder[0].cancel());
        holder[0] = new AudioCapture(() -> source);
        Outcome outcome = new Outcome();

        holder[0].record(MAX_MS, outcome);

        assertEquals(1, source.releases.get());
        assertNull(outcome.pcm.get());
        assertNull(outcome.error.get());
    }

    @Test
    public void aCancelBeforeTheFirstReadStillWins() {
        FakeSource source = new FakeSource(true, -1, false, () -> { });
        AudioCapture cancelled = new AudioCapture(() -> source);
        cancelled.cancel();
        Outcome outcome = new Outcome();

        cancelled.record(MAX_MS, outcome);

        assertEquals(0, source.reads);
        assertEquals(1, source.releases.get());
        assertNull(outcome.pcm.get());
    }

    @Test
    public void releasesOnARecorderError() {
        FakeSource source = new FakeSource(true, 2, false, () -> { });
        Outcome outcome = new Outcome();

        new AudioCapture(() -> source).record(MAX_MS, outcome);

        assertEquals(1, source.releases.get());
        assertNotNull(outcome.pcm.get());
    }

    @Test
    public void releasesWhenReadThrows() {
        FakeSource source = new FakeSource(true, -1, true, () -> { });
        Outcome outcome = new Outcome();

        new AudioCapture(() -> source).record(MAX_MS, outcome);

        assertEquals(1, source.releases.get());
        assertEquals(UtubotSpeechInput.ERROR_NO_MIC, outcome.error.get());
    }

    @Test
    public void releasesWhenTheRecorderCannotOpen() {
        FakeSource source = new FakeSource(false, -1, false, () -> { });
        Outcome outcome = new Outcome();

        new AudioCapture(() -> source).record(MAX_MS, outcome);

        assertEquals(1, source.releases.get());
        assertEquals(UtubotSpeechInput.ERROR_NO_MIC, outcome.error.get());
    }

    @Test
    public void endsBySilenceAfterSpeechAndReleases() {
        FakeSource source = new FakeSource(true, -1, false, () -> { }) {
            @Override
            public int read(short[] buffer, int length) {
                int n = super.read(buffer, length);

                if (reads > 3) {
                    java.util.Arrays.fill(buffer, 0, n, (short) 0);
                }

                return n;
            }
        };
        Outcome outcome = new Outcome();

        new AudioCapture(() -> source).record(MAX_MS * 30, outcome);

        assertEquals(1, source.releases.get());
        assertTrue("stopped long before the 30 s cap", outcome.pcm.get().length < AudioCapture.SAMPLE_RATE * 10);
    }

    private static FakeSource speechThenSilence(int loudReads) {
        return new FakeSource(true, -1, false, () -> { }) {
            @Override
            public int read(short[] buffer, int length) {
                int n = super.read(buffer, length);

                if (reads > loudReads) {
                    java.util.Arrays.fill(buffer, 0, n, (short) 0);
                }

                return n;
            }
        };
    }

    @Test
    public void aDescriptionWaitsForItsLongerSilenceBeforeEnding() {
        int loudReads = 3;
        Outcome search = new Outcome();
        Outcome describe = new Outcome();

        new AudioCapture(() -> speechThenSilence(loudReads)).record(MAX_MS * 30, UtubotSilenceGate.END_SILENCE_MS, search);
        new AudioCapture(() -> speechThenSilence(loudReads)).record(MAX_MS * 30, UtubotSilenceGate.DESCRIBE_END_SILENCE_MS, describe);

        int loudMs = loudReads * AudioCapture.BUFFER_SAMPLES * 1000 / AudioCapture.SAMPLE_RATE;
        int searchMs = search.pcm.get().length * 1000 / AudioCapture.SAMPLE_RATE;
        int describeMs = describe.pcm.get().length * 1000 / AudioCapture.SAMPLE_RATE;

        assertTrue("search ends after its 1.5 s of silence", searchMs <= loudMs + UtubotSilenceGate.END_SILENCE_MS + 200);
        assertTrue("a description is still recording after 3 s of silence", describeMs >= loudMs + 3_000);
        assertTrue("and ends at its 4 s", describeMs <= loudMs + UtubotSilenceGate.DESCRIBE_END_SILENCE_MS + 200);
    }

    @Test
    public void everyChunkReportsItsLevelAndTheTimeRecorded() {
        Outcome outcome = new Outcome();

        new AudioCapture(() -> new FakeSource(true, -1, false, () -> { })).record(MAX_MS, outcome);

        assertEquals(MAX_MS / 100, outcome.levels.get());
        assertEquals(MAX_MS, outcome.lastElapsedMs.get());
    }
}
