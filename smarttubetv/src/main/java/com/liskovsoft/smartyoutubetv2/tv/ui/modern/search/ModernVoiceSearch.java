package com.liskovsoft.smartyoutubetv2.tv.ui.modern.search;

import android.content.Context;
import android.content.Intent;
import android.os.Handler;
import android.os.Looper;
import android.speech.RecognizerIntent;

import androidx.annotation.Nullable;

import com.liskovsoft.sharedutils.helpers.PermissionHelpers;
import com.liskovsoft.sharedutils.mylogger.Log;
import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.prefs.SearchData;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotManager;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotSettings;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotSpeechInput;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotSystemRecognizer;
import com.liskovsoft.sharedutils.helpers.MessageHelpers;

import net.gotev.speech.GoogleVoiceTypingDisabledException;
import net.gotev.speech.Speech;
import net.gotev.speech.SpeechDelegate;
import net.gotev.speech.SpeechRecognitionNotAvailable;

import java.util.List;

/**
 * The one voice search of the app (YouTube search, films search). The default engine is our own: the
 * TV's microphone is read in this process ({@link UtubotSpeechInput}), the text comes from the u·tubot
 * server, and the platform speech service is never started, so a force stop always frees the
 * microphone. The platform recogniser ({@link UtubotSystemRecognizer}), the system voice screen and the
 * Gotev library stay as engines the owner can choose (opt-in only: never a silent fallback). {@link #stop()} releases every engine; call it from
 * onPause, onStop and onDestroy of the screen. Main thread only.
 */
public final class ModernVoiceSearch {
    private static final String TAG = ModernVoiceSearch.class.getSimpleName();
    /** A search phrase is short: hard cap of one recording. */
    public static final int MAX_SECONDS = 15;
    private final Context mContext;
    private final Callback mCallback;
    private final Handler mHandler = new Handler(Looper.getMainLooper());
    private UtubotSystemRecognizer mRecognizer;
    private UtubotSpeechInput mOwn;
    private boolean mIsGotevActive;
    private boolean mIsListening;

    public interface Callback {
        void onListening(boolean listening);
        void onPartialResult(String text);
        void onResult(String text);
        /**
         * The chosen recognizer isn't available: use the system voice screen.
         */
        void onStartIntent(Intent intent);
        /**
         * The recording ended and the server is turning it into text.
         */
        default void onTranscribing() {
        }

        /** The recording ended and nothing came of it (silence, a server error): the screen goes back to typing */
        default void onNoResult() {
        }
    }

    public ModernVoiceSearch(Context context, Callback callback) {
        mContext = context;
        mCallback = callback;
    }

    public static Intent createIntent() {
        Intent intent = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
        intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
        return intent;
    }

    public boolean isListening() {
        return mIsListening;
    }

    /** The mic button: starts listening, or ends the recording and uses what was heard. */
    public void toggle() {
        if (mIsListening) {
            finishNow();
        } else {
            start();
        }
    }

    /** Ends the recording now and searches for what was heard (own engine); the other engines just stop. */
    public void finishNow() {
        if (mOwn != null) {
            mCallback.onTranscribing();
            mOwn.stopRecording();
        } else {
            stop();
        }
    }

    public void start() {
        stop();

        switch (SearchData.instance(mContext).getSpeechRecognizerType()) {
            case SearchData.SPEECH_RECOGNIZER_UTUBOT:
                if (UtubotSettings.instance(mContext).isConfigured()) {
                    startOwn();
                } else {
                    MessageHelpers.showMessage(mContext, R.string.utubot_voice_needs_server);
                }
                break;
            case SearchData.SPEECH_RECOGNIZER_SYSTEM:
                startSystem();
                break;
            case SearchData.SPEECH_RECOGNIZER_GOTEV:
                startGotev();
                break;
            default:
                mCallback.onStartIntent(createIntent());
        }
    }

    /** Releases the microphone from every engine; the recording or recognition is thrown away. */
    public void stop() {
        if (mOwn != null) {
            mOwn.cancel();
            mOwn = null;
        }

        if (mRecognizer != null) {
            mRecognizer.release();
            mRecognizer = null;
        }

        if (mIsGotevActive) {
            mIsGotevActive = false;
            try {
                Speech.getInstance().stopListening();
                Speech.getInstance().shutdown();
            } catch (IllegalArgumentException | NoSuchMethodError e) { // Speech service not registered/Android 4
                Log.e(TAG, "Gotev stop error: %s", e.getMessage());
            }
        }

        setListening(false);
    }

    private void setListening(boolean listening) {
        if (mIsListening != listening) {
            mIsListening = listening;
            mCallback.onListening(listening);
        } else if (!listening) {
            mCallback.onListening(false);
        }
    }

    private void startOwn() {
        UtubotSpeechInput input = new UtubotSpeechInput(mContext, UtubotManager.instance(mContext).newClient());
        mOwn = input;
        input.describe(null, MAX_SECONDS, new UtubotSpeechInput.Listener() {
            @Override
            public void onProgress(String message) {
                mHandler.post(() -> {
                    if (mOwn == input) {
                        setListening(true);
                    }
                });
            }

            @Override
            public void onText(String text) {
                mHandler.post(() -> {
                    if (mOwn == input) {
                        mOwn = null;
                        setListening(false);
                        mCallback.onResult(text);
                    }
                });
            }

            @Override
            public void onError(String message) {
                mHandler.post(() -> {
                    if (mOwn != input) {
                        return;
                    }

                    mOwn = null;
                    setListening(false);

                    MessageHelpers.showMessage(mContext, message);
                    mCallback.onNoResult();
                });
            }
        });
    }

    private void startSystem() {
        mRecognizer = new UtubotSystemRecognizer(mContext, new UtubotSystemRecognizer.Callback() {
            @Override
            public void onListening(boolean listening) {
                setListening(listening);
            }

            @Override
            public void onPartial(String text) {
                mCallback.onPartialResult(text);
            }

            @Override
            public void onResults(List<String> texts) {
                if (!texts.isEmpty()) {
                    mCallback.onResult(texts.get(0));
                }
            }

            @Override
            public void onError(int error) {
                Log.e(TAG, "Recognizer error: %s", error);

                if (error == android.speech.SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS) {
                    mCallback.onStartIntent(createIntent());
                }
            }
        });

        // Same requirement as the classic search bar
        if (!mRecognizer.isAvailable()) {
            mRecognizer = null;
            mCallback.onStartIntent(createIntent());
            return;
        }

        if (!PermissionHelpers.hasMicPermissions(mContext)) {
            // Asks for the permission, the screen is used meanwhile
            mRecognizer = null;
            PermissionHelpers.verifyMicPermissions(mContext);
            mCallback.onStartIntent(createIntent());
            return;
        }

        if (!mRecognizer.start(UtubotSystemRecognizer.dictationIntent(true, null))) {
            mRecognizer = null;
            mCallback.onStartIntent(createIntent());
        }
    }

    @SuppressWarnings("deprecation")
    private void startGotev() {
        try {
            Speech.init(mContext);
            PermissionHelpers.verifyMicPermissions(mContext);
            mIsGotevActive = true;
            Speech.getInstance().startListening(new SpeechDelegate() {
                @Override
                public void onStartOfSpeech() {
                    setListening(true);
                }

                @Override
                public void onSpeechRmsChanged(float value) {
                }

                @Override
                public void onSpeechPartialResults(List<String> results) {
                    StringBuilder text = new StringBuilder();
                    for (String result : results) {
                        text.append(result).append(" ");
                    }
                    mCallback.onPartialResult(text.toString().trim());
                }

                @Override
                public void onSpeechResult(String result) {
                    mIsGotevActive = false;
                    setListening(false);
                    mCallback.onResult(result);
                }
            });
        } catch (SpeechRecognitionNotAvailable | GoogleVoiceTypingDisabledException | IllegalArgumentException e) {
            Log.e(TAG, "Gotev recognizer not available: %s", e.getMessage());
            mIsGotevActive = false;
            mCallback.onStartIntent(createIntent());
        }
    }
}
