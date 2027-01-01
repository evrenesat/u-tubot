package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.app.Activity;
import android.view.KeyEvent;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.EditText;

import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import java.util.ArrayList;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertSame;
import static org.junit.Assert.assertTrue;

/** The describe-by-voice sheet: every button is focusable and the focus starts on the primary action. */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotCutSpeechViewTest {
    private Activity mActivity;
    private UtubotCutSpeechView mView;
    private final List<String> mDescriptions = new ArrayList<>();

    @Before
    public void setUp() {
        mActivity = Robolectric.buildActivity(Activity.class).setup().get();
        mView = new UtubotCutSpeechView(mActivity, new UtubotClient("http://127.0.0.1:1/", "token"), mDescriptions::add, null, 5);
        mActivity.setContentView(mView, new ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        mView.mSpeech.cancel();
        mView.requestFocus();
    }

    private List<Button> buttons() {
        List<Button> found = new ArrayList<>();
        collect(mView, found);
        return found;
    }

    private static void collect(View view, List<Button> into) {
        if (view instanceof Button) {
            into.add((Button) view);
        } else if (view instanceof ViewGroup) {
            ViewGroup group = (ViewGroup) view;
            for (int i = 0; i < group.getChildCount(); i++) {
                collect(group.getChildAt(i), into);
            }
        }
    }

    private void transcript(String text) {
        mView.post(() -> { });
        mDescriptionListener().onText(text);
        org.robolectric.shadows.ShadowLooper.idleMainLooper();
    }

    private UtubotSpeechInput.Listener mDescriptionListener() {
        try {
            java.lang.reflect.Field field = UtubotCutSpeechView.class.getDeclaredField("mDescribeListener");
            field.setAccessible(true);
            return (UtubotSpeechInput.Listener) field.get(mView);
        } catch (ReflectiveOperationException e) {
            throw new AssertionError(e);
        }
    }

    private static void press(View view, int keyCode) {
        view.dispatchKeyEvent(new KeyEvent(KeyEvent.ACTION_DOWN, keyCode));
        view.dispatchKeyEvent(new KeyEvent(KeyEvent.ACTION_UP, keyCode));
    }

    private Button button(String text) {
        for (Button button : buttons()) {
            if (button.getText().toString().equals(text) && button.getVisibility() == View.VISIBLE) {
                return button;
            }
        }
        throw new AssertionError("No visible button: " + text);
    }

    private EditText transcriptBox() {
        return findEditText(mView);
    }

    private static EditText findEditText(View view) {
        if (view instanceof EditText) {
            return (EditText) view;
        }
        if (view instanceof ViewGroup) {
            ViewGroup group = (ViewGroup) view;
            for (int i = 0; i < group.getChildCount(); i++) {
                EditText found = findEditText(group.getChildAt(i));
                if (found != null) {
                    return found;
                }
            }
        }
        return null;
    }

    private void sayMore() {
        button(mActivity.getString(com.liskovsoft.smartyoutubetv2.common.R.string.utubot_speech_say_more)).performClick();
        mView.mSpeech.cancel();
        org.robolectric.shadows.ShadowLooper.idleMainLooper();
    }

    private void error(String message) {
        mDescriptionListener().onError(message);
        org.robolectric.shadows.ShadowLooper.idleMainLooper();
    }

    private String statusText() {
        try {
            java.lang.reflect.Field field = UtubotCutSpeechView.class.getDeclaredField("mStatus");
            field.setAccessible(true);
            return ((android.widget.TextView) field.get(mView)).getText().toString();
        } catch (ReflectiveOperationException e) {
            throw new AssertionError(e);
        }
    }

    @Test
    public void sayMoreAppendsTheSecondRecordingToTheFirst() {
        transcript("only the interview");
        sayMore();
        transcript("without the ads");

        assertEquals("only the interview without the ads", transcriptBox().getText().toString());
    }

    @Test
    public void aFailedSecondRecordingKeepsTheText() {
        transcript("only the interview");
        sayMore();
        error("Could not record the description: timeout");

        assertEquals("only the interview", transcriptBox().getText().toString());
        Button useThis = button(mActivity.getString(com.liskovsoft.smartyoutubetv2.common.R.string.utubot_speech_use));
        assertEquals(mActivity.getString(com.liskovsoft.smartyoutubetv2.common.R.string.utubot_speech_use), useThis.getText().toString());
        assertEquals("Could not record the description: timeout", statusText());
    }

    @Test
    public void startOverClearsTheText() {
        transcript("only the interview");
        button(mActivity.getString(com.liskovsoft.smartyoutubetv2.common.R.string.utubot_speech_start_over)).performClick();
        mView.mSpeech.cancel();
        org.robolectric.shadows.ShadowLooper.idleMainLooper();

        assertEquals("", transcriptBox().getText().toString());
    }

    @Test
    public void aHandEditSurvivesASecondRecording() {
        transcript("only the interview");
        transcriptBox().setText("a hand edit");
        sayMore();
        transcript("without the ads");

        assertEquals("a hand edit without the ads", transcriptBox().getText().toString());
    }

    @Test
    public void theRemoteReachesUseSayMoreAndStartOver() {
        transcript("only the interview");
        Button useThis = (Button) mView.findFocus();
        assertEquals(mActivity.getString(com.liskovsoft.smartyoutubetv2.common.R.string.utubot_speech_use), useThis.getText().toString());

        View sayMore = useThis.focusSearch(View.FOCUS_DOWN);
        assertEquals(mActivity.getString(com.liskovsoft.smartyoutubetv2.common.R.string.utubot_speech_say_more), ((Button) sayMore).getText().toString());

        View startOver = sayMore.focusSearch(View.FOCUS_DOWN);
        assertEquals(mActivity.getString(com.liskovsoft.smartyoutubetv2.common.R.string.utubot_speech_start_over), ((Button) startOver).getText().toString());

        assertSame(sayMore, startOver.focusSearch(View.FOCUS_UP));
    }

    @Test
    public void whileRecordingTheFocusStartsOnStop() {
        View focused = mView.findFocus();

        assertTrue(focused instanceof Button);
        assertEquals(mActivity.getString(com.liskovsoft.smartyoutubetv2.common.R.string.utubot_speech_stop), ((Button) focused).getText().toString());
    }

    @Test
    public void everyButtonCanTakeTheFocus() {
        transcript("a quiet film about a lighthouse");

        assertTrue(buttons().size() >= 2);
        for (Button button : buttons()) {
            assertTrue(button.isFocusable());
        }
    }

    @Test
    public void onTheReviewTheFocusStartsOnUseThisAndTheDpadReachesEveryControl() {
        transcript("a quiet film about a lighthouse");
        Button useThis = (Button) mView.findFocus();

        assertEquals(mActivity.getString(com.liskovsoft.smartyoutubetv2.common.R.string.utubot_speech_use), useThis.getText().toString());

        View below = useThis.focusSearch(View.FOCUS_DOWN);
        assertTrue("down reaches Record again", below instanceof Button && below != useThis);
        assertSame("and up comes back", useThis, below.focusSearch(View.FOCUS_UP));
        assertTrue("up from Use this reaches the text field", useThis.focusSearch(View.FOCUS_UP) instanceof EditText);
    }

    @Test
    public void okOnUseThisHandsTheEditedTextOver() {
        transcript("  a quiet film about a lighthouse ");
        Button useThis = (Button) mView.findFocus();

        useThis.performClick();

        assertEquals(1, mDescriptions.size());
        assertEquals("a quiet film about a lighthouse", mDescriptions.get(0));
    }

    @Test
    public void okStopsTheRecordingFromAnyFocus() {
        View stop = mView.findFocus();
        mView.requestFocus(); // the focus is wherever it is: OK still stops
        press(mView, KeyEvent.KEYCODE_DPAD_CENTER);

        assertEquals("the Stop button is gone while it transcribes", View.GONE, stop.getVisibility());
    }
}
