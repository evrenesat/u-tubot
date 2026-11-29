package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.media.AudioFormat;
import android.media.AudioRecord;
import android.media.MediaRecorder;
import androidx.annotation.Nullable;

import java.util.Arrays;
import java.util.function.Supplier;

/**
 * The real {@link UtubotSpeechInput.Capture}: the TV's {@link AudioRecord} on the voice-recognition
 * source, read as 16 kHz 16-bit mono PCM (so 50 s stays under the backend's upload cap as an
 * uncompressed WAV). It blocks until the maximum length, {@link #stop()} (the owner tapped stop) or
 * {@link #cancel()}, or the {@link UtubotSilenceGate} (silence after speech, or no speech at all). The
 * recorder is released in a finally on every one of those exits. A recorder that cannot start reports {@link #ERROR_NO_MIC} (the caller decides on a fallback); a recording that is silent reports
 * {@link UtubotSpeechInput#ERROR_EMPTY}.
 */
final class AudioCapture implements UtubotSpeechInput.Capture {
    static final int SAMPLE_RATE = 16_000;
    static final int BUFFER_SAMPLES = 1_600; // 100 ms chunks
    private static final int MS_PER_SECOND = 1000;

    static final String ERROR_NO_MIC = UtubotSpeechInput.ERROR_NO_MIC;

    private final Supplier<Source> mSourceFactory;
    private volatile boolean mStopped;
    private volatile boolean mCancelled;

    AudioCapture() {
        this(RecordSource::new);
    }

    AudioCapture(Supplier<Source> sourceFactory) {
        mSourceFactory = sourceFactory;
    }

    @Override
    public void record(int maxDurationMs, Result result) {
        record(maxDurationMs, UtubotSilenceGate.END_SILENCE_MS, result);
    }

    @Override
    public void record(int maxDurationMs, int endSilenceMs, Result result) {
        short[] pcm;

        try {
            pcm = capture(maxDurationMs, endSilenceMs, result);
        } finally {
            // Reset after the run, not before: a cancel that arrives before the first read must still win.
            mStopped = false;
        }

        if (mCancelled) {
            mCancelled = false;
            return;
        }

        if (pcm == null) {
            result.onError(ERROR_NO_MIC);
        } else if (!UtubotSpeechProbe.isUsable(pcm)) {
            result.onError(UtubotSpeechInput.ERROR_EMPTY);
        } else {
            result.onPcm(pcm, SAMPLE_RATE, 1);
        }
    }

    /** The microphone behind the loop; the real one is an {@link AudioRecord}, a fake in the tests. */
    interface Source {
        /** Opens and starts the recorder; null when it cannot be used. Anything it opened is released here on failure. */
        boolean open();

        /** Reads up to {@code length} samples; negative on a recorder error. */
        int read(short[] buffer, int length);

        /** Stops and releases the recorder. Must be safe to call after a failed open and more than once. */
        void release();
    }

    private static final class RecordSource implements Source {
        @Nullable private AudioRecord mRecord;

        @Override
        public boolean open() {
            int bufferSize = Math.max(
                    AudioRecord.getMinBufferSize(SAMPLE_RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT),
                    BUFFER_SAMPLES * 2);

            try {
                mRecord = new AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, SAMPLE_RATE,
                        AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, bufferSize);

                if (mRecord.getState() != AudioRecord.STATE_INITIALIZED) {
                    release();
                    return false;
                }

                mRecord.startRecording();
                return true;
            } catch (Exception ignored) {
                release();
                return false;
            }
        }

        @Override
        public int read(short[] buffer, int length) {
            return mRecord.read(buffer, 0, length);
        }

        @Override
        public void release() {
            AudioRecord record = mRecord;
            mRecord = null;

            if (record == null) {
                return;
            }

            try {
                record.stop();
            } catch (Exception ignored) {
                // Not recording: nothing to stop.
            }

            record.release();
        }
    }

    /** The PCM heard until the cap, a stop, a cancel or the silence gate; null when the recorder could not run or read nothing. */
    @Nullable
    private short[] capture(int maxDurationMs, int endSilenceMs, Result result) {
        Source source = mSourceFactory.get();

        if (!source.open()) {
            source.release();
            return null;
        }

        int totalSamples = SAMPLE_RATE * maxDurationMs / MS_PER_SECOND;
        short[] all = new short[totalSamples];
        short[] chunk = new short[BUFFER_SAMPLES];
        int read = 0;
        UtubotSilenceGate gate = new UtubotSilenceGate(endSilenceMs);

        try {
            while (read < totalSamples && !mStopped && !mCancelled) {
                int n = source.read(chunk, Math.min(chunk.length, totalSamples - read));

                if (n < 0) {
                    break;
                }

                System.arraycopy(chunk, 0, all, read, n);
                read += n;

                float rms = UtubotSpeechProbe.measureRms(Arrays.copyOf(chunk, n));
                result.onLevel(rms, read * MS_PER_SECOND / SAMPLE_RATE);

                if (gate.onChunk(rms, n * MS_PER_SECOND / SAMPLE_RATE)) {
                    break;
                }
            }
        } catch (Exception ignored) {
            // The recorder stopped out from under us (a call, a device change): keep what was read.
        } finally {
            source.release();
        }

        return read <= 0 ? null : Arrays.copyOf(all, read);
    }

    @Override
    public void stop() {
        mStopped = true;
    }

    @Override
    public void cancel() {
        mCancelled = true;
    }
}
