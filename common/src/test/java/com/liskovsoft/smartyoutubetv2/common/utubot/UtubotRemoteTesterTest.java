package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.app.Activity;
import android.view.KeyEvent;

import com.liskovsoft.smartyoutubetv2.common.R;

import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;
import org.robolectric.shadows.ShadowToast;

import java.util.Arrays;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotRemoteTesterTest {
    private static final String YELLOW = "KEYCODE_PROG_YELLOW";
    private static final String BACK = "KEYCODE_BACK";
    private static final int BUTTON = KeyEvent.KEYCODE_BUTTON_1;
    private Activity mActivity;
    private UtubotSettings mSettings;

    @Before
    public void setUp() {
        mActivity = Robolectric.buildActivity(Activity.class).setup().get();
        mSettings = UtubotSettings.instance(mActivity);
        StoredSettings.cleared(mSettings).commit();
        ShadowToast.reset();
    }

    @Test
    public void withoutKeysTheTesterSaysItIsWaiting() {
        List<String> lines = UtubotRemoteTester.lines(new RemoteKeyLog(), mActivity, 0);

        assertEquals(Arrays.asList(mActivity.getString(R.string.utubot_remote_test_waiting)), lines);
    }

    @Test
    public void theLinesAreTheLastEventsNewestFirst() {
        RemoteKeyLog log = new RemoteKeyLog();
        log.record(KeyEvent.KEYCODE_PROG_YELLOW, YELLOW, KeyEvent.ACTION_DOWN, 0, 0);
        log.record(KeyEvent.KEYCODE_PROG_YELLOW, YELLOW, KeyEvent.ACTION_UP, 0, 100);
        log.record(KeyEvent.KEYCODE_BACK, BACK, KeyEvent.ACTION_DOWN, 0, 200);

        List<String> lines = UtubotRemoteTester.lines(log, mActivity, 300);

        assertEquals(2, lines.size());
        assertEquals("KEYCODE_BACK 4  down  repeat 0", lines.get(0));
        assertEquals("KEYCODE_PROG_YELLOW 185  up  repeat 0", lines.get(1));
    }

    @Test
    public void aTesterThatIsNotOpenTakesNoKeys() {
        assertFalse(UtubotRemoteTester.isShown());
        assertFalse(UtubotRemoteTester.onKeyEvent(new KeyEvent(KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_BACK)));
    }

    @Test
    public void theHoldToCloseIsOneSecond() {
        assertEquals(1000, UtubotRemoteTester.CLOSE_HOLD_MS);
        assertEquals(RemoteKeyLog.LONG_PRESS_MS, 500);
    }

    @Test
    public void theCloseByThreeBackPressesWithinTwoSecondsAndTheIdleCloseAreSet() {
        assertEquals(3, UtubotRemoteTester.BACK_TRIPLE_COUNT);
        assertEquals(2000, UtubotRemoteTester.BACK_TRIPLE_MS);
        assertEquals(15_000, UtubotRemoteTester.IDLE_CLOSE_MS);
    }

    @Test
    public void theUpDownAndOkGoOnToTheDialogAndTheOtherKeysAreUsedByTheTester() {
        assertTrue(UtubotRemoteTester.isPassedToDialog(KeyEvent.KEYCODE_DPAD_UP));
        assertTrue(UtubotRemoteTester.isPassedToDialog(KeyEvent.KEYCODE_DPAD_DOWN));
        assertTrue(UtubotRemoteTester.isPassedToDialog(KeyEvent.KEYCODE_DPAD_CENTER));
        assertTrue(UtubotRemoteTester.isPassedToDialog(KeyEvent.KEYCODE_ENTER));
        assertFalse(UtubotRemoteTester.isPassedToDialog(BUTTON));
        assertFalse(UtubotRemoteTester.isPassedToDialog(KeyEvent.KEYCODE_PROG_YELLOW));
        assertFalse(UtubotRemoteTester.isPassedToDialog(KeyEvent.KEYCODE_BACK));
    }

    /**
     * LEFT and RIGHT close the dialog (AppDialogActivity), so the tester uses them and logs them instead of passing them on
     */
    @Test
    public void leftAndRightAreUsedByTheTesterAndDoNotCloseTheDialog() {
        assertFalse(UtubotRemoteTester.isPassedToDialog(KeyEvent.KEYCODE_DPAD_LEFT));
        assertFalse(UtubotRemoteTester.isPassedToDialog(KeyEvent.KEYCODE_DPAD_RIGHT));
    }

    @Test
    public void learnKeyCodeIsUnknownWhileTheTesterIsClosed() {
        assertEquals(KeyEvent.KEYCODE_UNKNOWN, UtubotRemoteTester.learnKeyCode());
    }

    @Test
    public void aLearnedKeyIsStoredAndAnnounced() {
        assertTrue(UtubotRemoteTester.learn(mActivity, BUTTON));
        assertTrue(mSettings.getContextMenuKeys().contains(BUTTON));
        assertTrue(ShadowToast.getTextOfLatestToast()
                .contains(UtubotSettingsPresenter.contextKeyName(mActivity, BUTTON)));
    }

    @Test
    public void backIsRefusedAndStoresNothing() {
        assertFalse(UtubotRemoteTester.learn(mActivity, KeyEvent.KEYCODE_BACK));
        assertEquals(ContextKeys.DEFAULT_KEYS, mSettings.getContextMenuKeys());
        assertEquals(mActivity.getString(R.string.utubot_remote_key_invalid), ShadowToast.getTextOfLatestToast());
    }

    @Test
    public void noKeyYetIsRefused() {
        assertFalse(UtubotRemoteTester.learn(mActivity, KeyEvent.KEYCODE_UNKNOWN));
        assertEquals(ContextKeys.DEFAULT_KEYS, mSettings.getContextMenuKeys());
        assertEquals(mActivity.getString(R.string.utubot_remote_key_invalid), ShadowToast.getTextOfLatestToast());
    }
}