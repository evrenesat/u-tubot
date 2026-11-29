package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;
import android.content.Intent;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.speech.RecognitionListener;
import android.speech.RecognizerIntent;
import android.speech.SpeechRecognizer;
import androidx.annotation.Nullable;

import java.util.ArrayList;
import java.util.List;

/**
 * The one place the platform {@link SpeechRecognizer} is used. The platform speech service (the Google
 * app) keeps the microphone while a recognizer it serves is neither cancelled nor destroyed, and a
 * force stop of the app does not free it. So every exit (result, error, timeout, {@link #release()})
 * runs {@code cancel()} and then {@code destroy()}, once, and a hard timeout ends a session that
 * never answers. Main thread only.
 */
public final class UtubotSystemRecognizer {
    /** A session that has not answered after this long is cancelled. */
    public static final long HARD_TIMEOUT_MS = 20_000;

    /** What a result, partial result or error reports; always on the main thread. */
    public interface Callback {
        void onListening(boolean listening);

        void onPartial(String text);

        void onResults(List<String> texts);

        void onError(int error);
    }

    /** The platform recogniser, replaceable in tests. */
    interface Engine {
        void start(Intent intent, RecognitionListener listener);

        void cancel();

        void destroy();
    }

    interface Factory {
        boolean isAvailable(Context context);

        Engine create(Context context);
    }

    private static final Factory PLATFORM = new Factory() {
        @Override
        public boolean isAvailable(Context context) {
            return SpeechRecognizer.isRecognitionAvailable(context);
        }

        @Override
        public Engine create(Context context) {
            SpeechRecognizer recognizer = SpeechRecognizer.createSpeechRecognizer(context);

            return new Engine() {
                @Override
                public void start(Intent intent, RecognitionListener listener) {
                    recognizer.setRecognitionListener(listener);
                    recognizer.startListening(intent);
                }

                @Override
                public void cancel() {
                    recognizer.cancel();
                }

                @Override
                public void destroy() {
                    recognizer.destroy();
                }
            };
        }
    };

    private final Context mContext;
    private final Callback mCallback;
    private final Factory mFactory;
    private final Handler mHandler = new Handler(Looper.getMainLooper());
    private final Runnable mTimeout = this::onTimeout;
    @Nullable private Engine mEngine;

    public UtubotSystemRecognizer(Context context, Callback callback) {
        this(context, callback, PLATFORM);
    }

    UtubotSystemRecognizer(Context context, Callback callback, Factory factory) {
        mContext = context.getApplicationContext() != null ? context.getApplicationContext() : context;
        mCallback = callback;
        mFactory = factory;
    }

    public boolean isAvailable() {
        return mFactory.isAvailable(mContext);
    }

    public boolean isActive() {
        return mEngine != null;
    }

    /** The free-form dictation intent shared by every caller. */
    public static Intent dictationIntent(boolean partialResults, String callingPackage) {
        Intent intent = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
        intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
        intent.putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, partialResults);

        if (callingPackage != null) {
            intent.putExtra(RecognizerIntent.EXTRA_CALLING_PACKAGE, callingPackage);
        }

        return intent;
    }

    /** Starts listening; an earlier session is released first. Returns false when no recogniser exists. */
    public boolean start(Intent intent) {
        release();

        if (!mFactory.isAvailable(mContext)) {
            return false;
        }

        Engine engine;

        try {
            engine = mFactory.create(mContext);
        } catch (RuntimeException e) {
            return false;
        }

        mEngine = engine;
        mHandler.postDelayed(mTimeout, HARD_TIMEOUT_MS);

        try {
            engine.start(intent, new Listener(engine));
        } catch (RuntimeException e) {
            release();
            return false;
        }

        return true;
    }

    /** Ends the session without a result and frees the microphone. Safe to call at any time, any number of times. */
    public void release() {
        mHandler.removeCallbacks(mTimeout);
        Engine engine = mEngine;
        mEngine = null;

        if (engine == null) {
            return;
        }

        try {
            engine.cancel();
        } catch (RuntimeException ignored) {
            // The service is already gone: destroy still runs.
        }

        try {
            engine.destroy();
        } catch (RuntimeException ignored) {
            // Not bound any more.
        }

        mCallback.onListening(false);
    }

    private void onTimeout() {
        release();
        mCallback.onError(SpeechRecognizer.ERROR_SPEECH_TIMEOUT);
    }

    private final class Listener implements RecognitionListener {
        private final Engine mOwner;

        Listener(Engine owner) {
            mOwner = owner;
        }

        private boolean stale() {
            return mEngine != mOwner;
        }

        @Override
        public void onReadyForSpeech(Bundle params) {
            if (!stale()) {
                mCallback.onListening(true);
            }
        }

        @Override
        public void onBeginningOfSpeech() {
        }

        @Override
        public void onRmsChanged(float rmsdB) {
        }

        @Override
        public void onBufferReceived(byte[] buffer) {
        }

        @Override
        public void onEndOfSpeech() {
        }

        @Override
        public void onError(int error) {
            if (stale()) {
                return;
            }

            release();
            mCallback.onError(error);
        }

        @Override
        public void onResults(Bundle results) {
            if (stale()) {
                return;
            }

            release();
            List<String> texts = texts(results);
            mCallback.onResults(texts);
        }

        @Override
        public void onPartialResults(Bundle partialResults) {
            List<String> texts = texts(partialResults);

            if (!stale() && !texts.isEmpty()) {
                mCallback.onPartial(texts.get(0));
            }
        }

        @Override
        public void onEvent(int eventType, Bundle params) {
        }
    }

    private static List<String> texts(@Nullable Bundle bundle) {
        List<String> found = bundle != null ? bundle.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION) : null;
        List<String> clean = new ArrayList<>();

        if (found != null) {
            for (String text : found) {
                if (text != null && !text.trim().isEmpty()) {
                    clean.add(text);
                }
            }
        }

        return clean;
    }
}
