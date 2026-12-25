package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.app.Activity;
import android.content.Context;
import android.content.ContextWrapper;
import android.content.pm.PackageManager;
import androidx.annotation.Nullable;
import androidx.core.app.ActivityCompat;

import com.liskovsoft.smartyoutubetv2.common.misc.MotherActivity;

import java.io.IOException;

/**
 * Describe something by voice: capture the TV's microphone, transcribe it through the backend's
 * speech-to-text (`POST /v1/speech`), return the text. The capture is pluggable ({@link Capture})
 * so the record → WAV → upload pipeline is unit-tested with a fake, while the real
 * {@link android.media.AudioRecord} and the platform recogniser live in {@link AudioCapture}.
 *
 * The capture runs on a worker thread (recording blocks, and the upload is network). The platform
 * speech service is never involved: when the microphone cannot be opened the listener gets
 * {@link #ERROR_NO_MIC} and the caller decides (the voice search falls back to the system recogniser
 * only when the owner's setting says so). {@link #cancel()} releases the microphone from any thread.
 */
public final class UtubotSpeechInput {
    static final String PROGRESS_RECORDING = "Recording…";
    public static final String ERROR_NO_MIC = "This TV has no usable microphone; type the description.";
    static final String ERROR_EMPTY = "The recording had no speech; try again or type it.";

    static final int REQUEST_PERMISSION = 0x91;
    private static final int MS_PER_SECOND = 1000;

    /** Backend default recording budget; the backend enforces the real limit server-side. */
    public static final int DEFAULT_MAX_SECONDS = 50;
    /** A film cut is described at length: its cap (the backend's {@code speech_max_s} when larger is not read yet). */
    public static final int DESCRIBE_MAX_SECONDS = 120;

    /** Records audio, or returns the platform recogniser's text directly. Pluggable for tests. */
    public interface Capture {
        /** Records up to {@code maxDurationMs} (blocking; call off the main thread) and reports through {@code result}. */
        void record(int maxDurationMs, Result result);

        /** Same, with the silence after speech that ends it; a capture that cannot tell uses its own. */
        default void record(int maxDurationMs, int endSilenceMs, Result result) {
            record(maxDurationMs, result);
        }

        /** Ends the recording now and keeps what was heard so far. */
        void stop();

        /** Ends the recording now and throws it away. */
        void cancel();

        interface Result {
            void onProgress(String message);

            void onPcm(short[] pcm, int sampleRate, int channels);

            void onText(String text);

            void onError(String message);

            /** Loudness of the chunk just read and the time recorded so far. */
            default void onLevel(float rms, int elapsedMs) {
            }
        }
    }

    /** The result of a describe call; delivered on a worker thread, so a view posts to its own thread. */
    public interface Listener {
        void onProgress(String message);

        void onText(String text);

        void onError(String message);

        /** Loudness of the chunk just read and the time recorded so far; for a level meter. */
        default void onLevel(float rms, int elapsedMs) {
        }
    }

    /** One recording at a time in the whole process: a new one cancels the one still running. */
    @Nullable private static UtubotSpeechInput sActive;

    private final Context mContext;
    private final UtubotClient mClient;
    private final Capture mCapture;
    private volatile boolean mCancelled;
    private volatile boolean mAwaitingPermission;
    @Nullable private String mLanguageHint;
    private int mMaxSeconds;
    private int mEndSilenceMs = UtubotSilenceGate.END_SILENCE_MS;
    @Nullable private Listener mListener;
    @Nullable private Capture.Result mCaptureResult;

    public UtubotSpeechInput(Context context, UtubotClient client) {
        this(context, client, new AudioCapture());
    }

    UtubotSpeechInput(Context context, UtubotClient client, Capture capture) {
        mContext = context;
        mClient = client;
        mCapture = capture;
    }

    /**
     * Record, transcribe, and report through the listener.
     *
     * @param languageHint the caller's language, or null to follow the server's default
     * @param maxSeconds the recording cap (the backend's {@code speech_max_s})
     */
    public synchronized void describe(@Nullable String languageHint, int maxSeconds, Listener listener) {
        describe(languageHint, maxSeconds, UtubotSilenceGate.END_SILENCE_MS, listener);
    }

    /** As above, ending after {@code endSilenceMs} of silence following speech (a long description waits longer than a search). */
    public synchronized void describe(@Nullable String languageHint, int maxSeconds, int endSilenceMs, Listener listener) {
        mEndSilenceMs = endSilenceMs;

        if (listener == null) {
            return;
        }

        UtubotSpeechInput previous;

        synchronized (UtubotSpeechInput.class) {
            previous = sActive != this ? sActive : null;
            sActive = this;
        }

        if (previous != null) {
            previous.cancel();
        }

        mCancelled = false;
        mLanguageHint = languageHint;
        mMaxSeconds = maxSeconds;
        mListener = listener;
        mAwaitingPermission = false;
        listener.onProgress(PROGRESS_RECORDING);

        Activity activity = activityOf(mContext);

        if (activity != null && ActivityCompat.checkSelfPermission(activity, android.Manifest.permission.RECORD_AUDIO)
                != PackageManager.PERMISSION_GRANTED) {
            if (activity instanceof MotherActivity) {
                ((MotherActivity) activity).addOnPermissions(this::onPermissions);
            }
            ActivityCompat.requestPermissions(activity, new String[]{android.Manifest.permission.RECORD_AUDIO}, REQUEST_PERMISSION);
            mAwaitingPermission = true;
            return;
        }

        startCapture();
    }

    private void startCapture() {
        UtubotAudioState.log(mContext, UtubotAudioState.MOMENT_MIC_START);
        mCaptureResult = new Capture.Result() {
            @Override
            public void onProgress(String message) {
                mListener.onProgress(message);
            }

            @Override
            public void onPcm(short[] pcm, int sampleRate, int channels) {
                uploadPcm(pcm, sampleRate, channels);
            }

            @Override
            public void onText(String text) {
                finish(text);
            }

            @Override
            public void onError(String message) {
                onCaptureError(message);
            }

            @Override
            public void onLevel(float rms, int elapsedMs) {
                Listener listener = mListener;

                if (listener != null && !mCancelled) {
                    listener.onLevel(rms, elapsedMs);
                }
            }
        };
        Capture.Result result = mCaptureResult;
        Thread worker = new Thread(() -> {
            if (!mCancelled) {
                mCapture.record(mMaxSeconds * MS_PER_SECOND, mEndSilenceMs, result);
                UtubotAudioState.log(mContext, UtubotAudioState.MOMENT_MIC_END);
            }
        }, "utubot-speech");
        worker.setDaemon(true);
        worker.start();
    }

    private synchronized void onPermissions(int requestCode, String[] permissions, int[] grantResults) {
        if (requestCode != REQUEST_PERMISSION || !mAwaitingPermission) {
            return;
        }

        mAwaitingPermission = false;

        if (mCancelled) {
            return;
        }

        if (grantResults.length > 0 && grantResults[0] == PackageManager.PERMISSION_GRANTED) {
            startCapture();
        } else {
            fail(ERROR_NO_MIC);
        }
    }

    private void uploadPcm(short[] pcm, int sampleRate, int channels) {
        if (mCancelled) {
            return;
        }

        byte[] wav = UtubotWav.encode(pcm, sampleRate, channels);

        try {
            finish(mClient.speech(wav, "recording.wav", "audio/wav", mLanguageHint));
        } catch (IOException e) {
            fail(e.getMessage() != null ? e.getMessage() : ERROR_EMPTY);
        }
    }

    private void onCaptureError(String message) {
        fail(message);
    }

    private void finish(@Nullable String text) {
        if (mCancelled || mListener == null) {
            return;
        }

        String trimmed = text == null ? "" : text.trim();

        if (trimmed.isEmpty()) {
            fail(ERROR_EMPTY);
            return;
        }

        mListener.onText(trimmed);
    }

    private void fail(String message) {
        if (mCancelled || mListener == null) {
            return;
        }

        mListener.onError(message);
    }

    /** Ends the recording and transcribes what was heard (the "tap to stop" of the sheet). */
    public void stopRecording() {
        mCapture.stop();
    }

    /** Stops the capture and releases the microphone; safe to call from any thread. */
    public synchronized void cancel() {
        synchronized (UtubotSpeechInput.class) {
            if (sActive == this) {
                sActive = null;
            }
        }

        mCancelled = true;
        mCapture.cancel();
    }

    @Nullable
    private static Activity activityOf(Context context) {
        Context current = context;

        while (current instanceof ContextWrapper && !(current instanceof Activity)) {
            current = ((ContextWrapper) current).getBaseContext();
        }

        return current instanceof Activity ? (Activity) current : null;
    }
}
