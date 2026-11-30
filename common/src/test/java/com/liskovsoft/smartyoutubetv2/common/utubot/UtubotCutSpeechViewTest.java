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
