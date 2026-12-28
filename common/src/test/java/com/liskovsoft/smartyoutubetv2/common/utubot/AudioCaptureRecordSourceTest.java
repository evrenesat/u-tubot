package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.media.AudioRecord;
import android.media.MediaRecorder;

import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.Implementation;
import org.robolectric.annotation.Implements;

import java.util.concurrent.atomic.AtomicInteger;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertTrue;

/**
 * The real recorder of one source (UTB-589): a source that cannot start releases the record it built, so the next source of the
 * chain does not find the microphone held by the one before it.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 34, shadows = AudioCaptureRecordSourceTest.StuckAudioPath.class)
public class AudioCaptureRecordSourceTest {
    /** Every {@link AudioRecord} of this test: it starts when {@link #stuck} is false, and throws when it is true. */
    @Implements(AudioRecord.class)
    public static class StuckAudioPath {
        static final AtomicInteger starts = new AtomicInteger();
        static final AtomicInteger releases = new AtomicInteger();
        static volatile boolean stuck = true;

        @Implementation
        public void startRecording() throws IllegalStateException {
            starts.incrementAndGet();

            if (stuck) {
                throw new IllegalStateException("startRecording() failed");
            }
        }

        @Implementation
        public void release() {
            releases.incrementAndGet();
        }
    }

    @Before
    public void setUp() {
        StuckAudioPath.starts.set(0);
        StuckAudioPath.releases.set(0);
        StuckAudioPath.stuck = true;
    }

    @Test
    public void aRecordThatCannotStartIsReleased() {
        AudioCapture.RecordSource source = new AudioCapture.RecordSource(MediaRecorder.AudioSource.VOICE_RECOGNITION);

        assertFalse(source.open());
        assertEquals(1, StuckAudioPath.starts.get());
        assertEquals("the record the failed open built is released, not left to the finalizer", 1, StuckAudioPath.releases.get());
        assertNotNull("the reason reaches the player log", source.failure());
    }

    @Test
    public void aRecordThatStartsIsReleasedByRelease() {
        StuckAudioPath.stuck = false;
        AudioCapture.RecordSource source = new AudioCapture.RecordSource(MediaRecorder.AudioSource.DEFAULT);

        assertTrue(source.open());
        assertEquals(0, StuckAudioPath.releases.get());

        source.release();
        source.release();

        assertEquals("releasing twice is safe", 1, StuckAudioPath.releases.get());
    }
}