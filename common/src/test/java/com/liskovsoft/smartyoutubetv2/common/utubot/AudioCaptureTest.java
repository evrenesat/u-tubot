package com.liskovsoft.smartyoutubetv2.common.utubot;

import org.junit.After;
import org.junit.Rule;
import org.junit.Test;
import org.junit.rules.TemporaryFolder;

import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;
import java.util.function.IntFunction;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

/** The microphone is released on every way out of the recording loop, and the source chain (UTB-589) falls to the next source. */
public class AudioCaptureTest {
    private static final short LOUD = 3000;
    private static final int MAX_MS = 1000;

    @Rule
    public TemporaryFolder mFolder = new TemporaryFolder();

    @After
    public void tearDown() {
        UtubotPlayerLog.useForTesting(null);
        UtubotPlayerLog.setEnabled(true);
    }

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

    /** A chain member that opens or not, says why it failed and counts its releases (UTB-589). */
    private static final class ChainFake implements AudioCapture.Source {
        final boolean opens;
        final String failure;
        final AtomicInteger releases = new AtomicInteger();

        ChainFake(boolean opens, String failure) {
            this.opens = opens;
            this.failure = failure;
        }

        @Override
        public boolean open() {
            return opens;
        }

        @Override
        public int read(short[] buffer, int length) {
            java.util.Arrays.fill(buffer, 0, length, LOUD);
            return length;
        }

        @Override
        public void release() {
            releases.incrementAndGet();
        }

        @Override
        public String failure() {
            return failure;
        }
    }

    private static IntFunction<AudioCapture.Source> factory(List<ChainFake> made, Boolean[] opens, String reason) {
        return source -> {
            int index = source == AudioCapture.SOURCES[0] ? 0 : source == AudioCapture.SOURCES[1] ? 1 : 2;
            ChainFake fake = new ChainFake(opens[index], reason);
            made.add(fake);
            return fake;
        };
    }

    @Test
    public void theChainRecordsOnTheFirstSourceThatOpens() {
        UtubotPlayerLog.useForTesting(UtubotPlayerLog.createForTesting(mFolder.getRoot(), 8, 4096, 3));
        List<ChainFake> made = new ArrayList<>();
        Outcome outcome = new Outcome();

        new AudioCapture(() -> new AudioCapture.ChainSource(AudioCapture.SOURCES, factory(made, new Boolean[]{false, true, false}, "state=uninitialized")))
                .record(MAX_MS, outcome);

        assertNotNull(outcome.pcm.get());
        assertEquals("the failed first source is released", 1, made.get(0).releases.get());
        assertEquals("the source that recorded is released", 1, made.get(1).releases.get());
        assertEquals("the chain stops at the source that recorded", 2, made.size());
        List<String> tail = UtubotPlayerLog.tail(10);
        assertTrue(tail.toString(), tail.stream().anyMatch(line -> line.contains("mic.source") && line.contains("voice-recognition failed: state=uninitialized")));
        assertTrue(tail.toString(), tail.stream().anyMatch(line -> line.contains("mic.source") && line.contains("default used after 1 failed source(s)")));
    }

    @Test
    public void theChainSaysNoMicWhenEverySourceFails() {
        UtubotPlayerLog.useForTesting(UtubotPlayerLog.createForTesting(mFolder.getRoot(), 8, 4096, 3));
        List<ChainFake> made = new ArrayList<>();
        Outcome outcome = new Outcome();

        new AudioCapture(() -> new AudioCapture.ChainSource(AudioCapture.SOURCES, factory(made, new Boolean[]{false, false, false}, "state=uninitialized")))
                .record(MAX_MS, outcome);

        assertNull(outcome.pcm.get());
        assertEquals(UtubotSpeechInput.ERROR_NO_MIC, outcome.error.get());
        assertEquals(3, made.size());

        for (ChainFake fake : made) {
            assertEquals(1, fake.releases.get());
        }

        long failures = UtubotPlayerLog.tail(10).stream().filter(line -> line.contains("mic.source") && line.contains("failed")).count();
        assertEquals("every source that failed is one line", 3, failures);
    }

    @Test
    public void theChainLogsNothingWhenTheFirstSourceWorks() {
        UtubotPlayerLog.useForTesting(UtubotPlayerLog.createForTesting(mFolder.getRoot(), 8, 4096, 3));
        List<ChainFake> made = new ArrayList<>();
        Outcome outcome = new Outcome();

        new AudioCapture(() -> new AudioCapture.ChainSource(AudioCapture.SOURCES, factory(made, new Boolean[]{true, true, true}, null)))
                .record(MAX_MS, outcome);

        assertNotNull(outcome.pcm.get());
        assertTrue("a healthy TV adds no mic.source line", UtubotPlayerLog.tail(10).isEmpty());
    }

    @Test
    public void noSourceLinesWhenThePlayerLogIsOff() {
        UtubotPlayerLog.useForTesting(UtubotPlayerLog.createForTesting(mFolder.getRoot(), 8, 4096, 3));
        UtubotPlayerLog.setEnabled(false);
        List<ChainFake> made = new ArrayList<>();
        Outcome outcome = new Outcome();

        new AudioCapture(() -> new AudioCapture.ChainSource(AudioCapture.SOURCES, factory(made, new Boolean[]{false, false, false}, null)))
                .record(MAX_MS, outcome);

        assertEquals(UtubotSpeechInput.ERROR_NO_MIC, outcome.error.get());
        assertTrue(UtubotPlayerLog.tail(10).isEmpty());
    }

    @Test
    public void aReadErrorIsOneMicReadLine() {
        UtubotPlayerLog.useForTesting(UtubotPlayerLog.createForTesting(mFolder.getRoot(), 8, 4096, 3));
        Outcome outcome = new Outcome();

        new AudioCapture(() -> new FakeSource(true, 2, false, () -> { })).record(MAX_MS, outcome);

        assertNotNull("what was read before the error is kept", outcome.pcm.get());
        assertTrue(UtubotPlayerLog.tail(10).stream().anyMatch(line -> line.contains("mic.read") && line.contains("read error -1 after 3200 samples")));
    }

    @Test
    public void aReadErrorOnTheFirstChunkIsOneMicReadLine() {
        UtubotPlayerLog.useForTesting(UtubotPlayerLog.createForTesting(mFolder.getRoot(), 8, 4096, 3));
        Outcome outcome = new Outcome();

        new AudioCapture(() -> new FakeSource(true, 0, false, () -> { })).record(MAX_MS, outcome);

        assertNull(outcome.pcm.get());
        assertEquals(UtubotSpeechInput.ERROR_NO_MIC, outcome.error.get());
        assertEquals("the error is the one line, not the error and the empty recording", 1, micReadLines());
        assertTrue(UtubotPlayerLog.tail(10).stream().anyMatch(line -> line.contains("mic.read") && line.contains("read error -1 after 0 samples")));
    }

    @Test
    public void aReadThatThrowsIsOneMicReadLineWithTheMessageFirst() {
        UtubotPlayerLog.useForTesting(UtubotPlayerLog.createForTesting(mFolder.getRoot(), 8, 4096, 3));
        Outcome outcome = new Outcome();

        new AudioCapture(() -> new FakeSource(true, -1, true, () -> { })).record(MAX_MS, outcome);

        assertNull(outcome.pcm.get());
        assertEquals(UtubotSpeechInput.ERROR_NO_MIC, outcome.error.get());
        assertEquals(1, micReadLines());
        String line = UtubotPlayerLog.tail(10).stream().filter(item -> item.contains("mic.read")).findFirst().orElse("");
        assertTrue(line, line.contains("read threw recorder died (IllegalStateException)"));
    }

    private static long micReadLines() {
        return UtubotPlayerLog.tail(10).stream().filter(line -> line.contains("mic.read")).count();
    }
}
