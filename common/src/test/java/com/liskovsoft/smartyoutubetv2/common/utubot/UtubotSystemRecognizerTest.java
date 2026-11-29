package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;
import android.content.Intent;
import android.os.Bundle;
import android.speech.RecognitionListener;
import android.speech.SpeechRecognizer;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;
import org.robolectric.shadows.ShadowLooper;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

/** The platform recogniser is cancelled and destroyed on every exit, so the speech service lets go of the microphone. */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotSystemRecognizerTest {
    private Context mContext;
    private final List<String> mCalls = new ArrayList<>();
    private RecognitionListener mListener;
    private boolean mAvailable = true;
    private boolean mCancelThrows;
    private final List<String> mEvents = new ArrayList<>();
    private UtubotSystemRecognizer mRecognizer;

    @Before
    public void setUp() {
        mContext = RuntimeEnvironment.getApplication();
        UtubotSystemRecognizer.Factory factory = new UtubotSystemRecognizer.Factory() {
            @Override
            public boolean isAvailable(Context context) {
                return mAvailable;
            }

            @Override
            public UtubotSystemRecognizer.Engine create(Context context) {
                return new UtubotSystemRecognizer.Engine() {
                    @Override
                    public void start(Intent intent, RecognitionListener listener) {
                        mListener = listener;
                        mCalls.add("start");
                    }

                    @Override
                    public void cancel() {
                        mCalls.add("cancel");

                        if (mCancelThrows) {
                            throw new IllegalStateException("service gone");
                        }
                    }

                    @Override
                    public void destroy() {
                        mCalls.add("destroy");
                    }
                };
            }
        };
        mRecognizer = new UtubotSystemRecognizer(mContext, new UtubotSystemRecognizer.Callback() {
            @Override
            public void onListening(boolean listening) {
                mEvents.add("listening:" + listening);
            }

            @Override
            public void onPartial(String text) {
                mEvents.add("partial:" + text);
            }

            @Override
            public void onResults(List<String> texts) {
                mEvents.add("results:" + texts);
            }

            @Override
            public void onError(int error) {
                mEvents.add("error:" + error);
            }
        }, factory);
    }

    private static Bundle results(String... texts) {
        Bundle bundle = new Bundle();
        bundle.putStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION, new ArrayList<>(Arrays.asList(texts)));
        return bundle;
    }

    private void assertReleased() {
        assertEquals(Arrays.asList("start", "cancel", "destroy"), mCalls);
        assertFalse(mRecognizer.isActive());
    }

    @Test
    public void aResultCancelsThenDestroys() {
        assertTrue(mRecognizer.start(new Intent()));

        mListener.onResults(results("funny cats"));

        assertReleased();
        assertEquals(Arrays.asList("listening:false", "results:[funny cats]"), mEvents);
    }

    @Test
    public void anErrorCancelsThenDestroys() {
        mRecognizer.start(new Intent());

        mListener.onError(SpeechRecognizer.ERROR_NO_MATCH);

        assertReleased();
        assertTrue(mEvents.contains("error:" + SpeechRecognizer.ERROR_NO_MATCH));
    }

    @Test
    public void aSessionThatNeverAnswersIsCancelledByTheTimeout() {
        mRecognizer.start(new Intent());

        ShadowLooper.idleMainLooper(UtubotSystemRecognizer.HARD_TIMEOUT_MS + 1, java.util.concurrent.TimeUnit.MILLISECONDS);

        assertReleased();
        assertTrue(mEvents.contains("error:" + SpeechRecognizer.ERROR_SPEECH_TIMEOUT));
    }

    @Test
    public void releaseCancelsThenDestroysOnceNoMatterHowOftenItIsCalled() {
        mRecognizer.start(new Intent());

        mRecognizer.release();
        mRecognizer.release();

        assertReleased();
    }

    @Test
    public void destroyStillRunsWhenCancelThrows() {
        mCancelThrows = true;
        mRecognizer.start(new Intent());

        mRecognizer.release();

        assertReleased();
    }

    @Test
    public void startingAgainReleasesTheEarlierSession() {
        mRecognizer.start(new Intent());
        mRecognizer.start(new Intent());

        assertEquals(Arrays.asList("start", "cancel", "destroy", "start"), mCalls);
    }

    @Test
    public void aLateResultAfterReleaseIsIgnored() {
        mRecognizer.start(new Intent());
        RecognitionListener old = mListener;
        mRecognizer.release();
        mEvents.clear();

        old.onResults(results("late"));

        assertFalse(mEvents.toString(), mEvents.contains("results:[late]"));
    }

    @Test
    public void noRecognizerAvailableStartsNothing() {
        mAvailable = false;

        assertFalse(mRecognizer.start(new Intent()));
        assertTrue(mCalls.isEmpty());
    }

    @Test
    public void releaseCancelsTheTimeout() {
        mRecognizer.start(new Intent());
        mRecognizer.release();
        mEvents.clear();

        ShadowLooper.idleMainLooper(UtubotSystemRecognizer.HARD_TIMEOUT_MS + 1, java.util.concurrent.TimeUnit.MILLISECONDS);

        assertTrue(mEvents.isEmpty());
    }
}
