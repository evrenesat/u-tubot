package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.media.AudioFormat;
import android.media.AudioRecord;
import android.media.MediaRecorder;
import androidx.annotation.Nullable;
import androidx.annotation.VisibleForTesting;

import java.util.Arrays;
import java.util.function.IntFunction;
import java.util.function.Supplier;

/**
 * The real {@link UtubotSpeechInput.Capture}: the TV's {@link AudioRecord}, read as 16 kHz 16-bit mono PCM (so 50 s stays under the backend's upload cap as an
 * uncompressed WAV). It blocks until the maximum length, {@link #stop()} (the owner tapped stop) or
 * {@link #cancel()}, or the {@link UtubotSilenceGate} (silence after speech, or no speech at all). The
 * recorder is released in a finally on every one of those exits. The recorder is opened on the voice-recognition source and, when that one
 * cannot open, on the default and the plain mic ({@link ChainSource}, UTB-589: a TV whose speech source is stuck or missing still records);
 * every source that fails to open, a source used after failures and a read error is one {@code mic.source}/{@code mic.read} line of the player log,
 * so a TV with no usable microphone says why in its own log. A recorder that cannot start on any source reports {@link #ERROR_NO_MIC} (the caller decides on a fallback); a recording that is silent reports
 * {@link UtubotSpeechInput#ERROR_EMPTY}.
 */
final class AudioCapture implements UtubotSpeechInput.Capture {
    static final int SAMPLE_RATE = 16_000;
    static final int BUFFER_SAMPLES = 1_600; // 100 ms chunks
    private static final int MS_PER_SECOND = 1000;

    /** The audio sources tried in order (UTB-589): the speech one first, then the platform default and the plain mic. */
    static final int[] SOURCES = {
            MediaRecorder.AudioSource.VOICE_RECOGNITION,
            MediaRecorder.AudioSource.DEFAULT,
            MediaRecorder.AudioSource.MIC,
    };

    static final String ERROR_NO_MIC = UtubotSpeechInput.ERROR_NO_MIC;

    private final Supplier<Source> mSourceFactory;
    private volatile boolean mStopped;
    private volatile boolean mCancelled;

    AudioCapture() {
        this(() -> new ChainSource(SOURCES, RecordSource::new));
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
        /** Opens and starts the recorder; false when it cannot be used. Anything it opened is released here on failure. */
        boolean open();

        /** Reads up to {@code length} samples; negative on a recorder error. */
        int read(short[] buffer, int length);

        /** Stops and releases the recorder. Must be safe to call after a failed open and more than once. */
        void release();

        /** Why the last {@link #open()} failed; null when it succeeded or nothing was tried. For the player log (UTB-589). */
        default String failure() {
            return null;
        }
    }

    /**
     * Opens the first of the sources that works, in order (UTB-589): a TV whose voice-recognition source is stuck, held or missing
     * still records on the default or the plain mic. Every source that fails to open and every source used after failures is one
     * {@code mic.source} line of the player log, so the report says why the first source was not the one that recorded.
     */
    static final class ChainSource implements Source {
        private final int[] mSources;
        private final IntFunction<Source> mFactory;
        @Nullable private Source mOpened;

        ChainSource(int[] sources, IntFunction<Source> factory) {
            mSources = sources;
            mFactory = factory;
        }

        @Override
        public boolean open() {
            for (int index = 0; index < mSources.length; index++) {
                int source = mSources[index];
                Source candidate = mFactory.apply(source);

                if (candidate.open()) {
                    mOpened = candidate;

                    if (index > 0) {
                        logSource("source=" + sourceName(source) + " used after " + index + " failed source(s)");
                    }

                    return true;
                }

                candidate.release();
                String reason = candidate.failure();
                logSource("source=" + sourceName(source) + " failed" + (reason == null ? "" : ": " + reason));
            }

            return false;
        }

        @Override
        public int read(short[] buffer, int length) {
            Source opened = mOpened;
            return opened == null ? -1 : opened.read(buffer, length);
        }

        @Override
        public void release() {
            Source opened = mOpened;
            mOpened = null;

            if (opened != null) {
                opened.release();
            }
        }
    }

    private static void logSource(String detail) {
        if (UtubotPlayerLog.isEnabled()) {
            UtubotPlayerLog.event("mic.source", detail);
        }
    }

    private static void logRead(String detail) {
        if (UtubotPlayerLog.isEnabled()) {
            UtubotPlayerLog.event("mic.read", detail);
        }
    }

    static String sourceName(int source) {
        switch (source) {
            case MediaRecorder.AudioSource.VOICE_RECOGNITION:
                return "voice-recognition";
            case MediaRecorder.AudioSource.DEFAULT:
                return "default";
            case MediaRecorder.AudioSource.MIC:
                return "mic";
            default:
                return String.valueOf(source);
        }
    }

    /** The real recorder of one source; package private and visible for testing so its release path can be driven. */
    @VisibleForTesting
    static final class RecordSource implements Source {
        private final int mSource;
        @Nullable private AudioRecord mRecord;
        @Nullable private String mFailure;

        RecordSource(int source) {
            mSource = source;
        }

        @Override
        public boolean open() {
            int bufferSize = Math.max(
                    AudioRecord.getMinBufferSize(SAMPLE_RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT),
                    BUFFER_SAMPLES * 2);
            AudioRecord record = null;

            try {
                record = new AudioRecord(mSource, SAMPLE_RATE,
                        AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, bufferSize);
                int state = record.getState();

                if (state != AudioRecord.STATE_INITIALIZED) {
                    mFailure = "state=" + stateName(state);
                    return false;
                }

                record.startRecording();
                mRecord = record;
                return true;
            } catch (Exception e) {
                mFailure = reason(e);
                return false;
            } finally {
                // A record built here and not kept is released here: one whose startRecording() threw would hold the
                // microphone until its finalizer, and the next source of the chain would find it busy (UTB-589).
                if (record != null && record != mRecord) {
                    releaseRecord(record);
                }
            }
        }

        @Override
        public String failure() {
            return mFailure;
        }

        @Override
        public int read(short[] buffer, int length) {
            return mRecord.read(buffer, 0, length);
        }

        @Override
        public void release() {
            AudioRecord record = mRecord;
            mRecord = null;
            releaseRecord(record);
        }

        private static String stateName(int state) {
            return state == AudioRecord.STATE_INITIALIZED ? "initialized"
                    : state == AudioRecord.STATE_UNINITIALIZED ? "uninitialized" : String.valueOf(state);
        }
    }

    /** Stops and releases a record this class built; safe on null, on a record that never started and more than once. */
    private static void releaseRecord(@Nullable AudioRecord record) {
        if (record == null) {
            return;
        }

        try {
            record.stop();
        } catch (Exception ignored) {
            // Not recording, or never started: nothing to stop.
        }

        record.release();
    }

    /** Why a call failed, for the player log: the message first (it says what the platform refused), the class name after it. */
    private static String reason(Exception e) {
        String simpleName = e.getClass().getSimpleName();
        String message = e.getMessage();
        return message == null || message.isEmpty() ? simpleName : message + " (" + simpleName + ")";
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
        boolean failureLogged = false;
        UtubotSilenceGate gate = new UtubotSilenceGate(endSilenceMs);

        try {
            while (read < totalSamples && !mStopped && !mCancelled) {
                int n = source.read(chunk, Math.min(chunk.length, totalSamples - read));

                if (n < 0) {
                    logRead("read error " + n + " after " + read + " samples");
                    failureLogged = true;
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
        } catch (Exception e) {
            logRead("read threw " + reason(e));
            failureLogged = true;
            // The recorder stopped out from under us (a call, a device change): keep what was read.
        } finally {
            source.release();
        }

        if (read <= 0 && !mCancelled && !failureLogged) {
            logRead("opened but read no samples");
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
