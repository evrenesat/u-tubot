package com.liskovsoft.smartyoutubetv2.common.app.models.playback.controllers;

import android.content.Context;
import android.view.KeyEvent;

import com.liskovsoft.mediaserviceinterfaces.data.MediaItemMetadata;
import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.manager.PlayerUI;
import com.liskovsoft.smartyoutubetv2.common.app.views.PlaybackView;
import com.liskovsoft.smartyoutubetv2.common.prefs.PlayerData;

import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import java.lang.reflect.Field;
import java.lang.reflect.Proxy;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

/**
 * The fast seek button and its key: the click carries the state before it (like the sound off and the AFR buttons), and the button
 * follows the toggle, so an expired fast seek shows off again.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class PlayerUIControllerSeekBoostTest {
    private Context mContext;
    private PlayerData mData;
    private TestPlayerUIController mController;

    @Before
    public void setUp() {
        mContext = RuntimeEnvironment.getApplication();
        mData = PlayerData.instance(mContext);
        mData.clearSeekBoost();
        mController = new TestPlayerUIController(true);
        mController.attach(mContext);
    }

    @After
    public void tearDown() {
        mData.clearSeekBoost();
    }

    @Test
    public void buttonPress_onAnOffButton_turnsTheFastSeekOn() {
        mController.onButtonClicked(R.id.action_seek_boost, PlayerUI.BUTTON_OFF);

        assertTrue(mData.isSeekBoostEnabled());
        assertEquals(PlayerUI.BUTTON_ON, mController.seekBoostButtonState());
    }

    @Test
    public void buttonPress_onAnOnButton_turnsTheFastSeekOff() {
        mData.setSeekBoostEnabled(true);

        mController.onButtonClicked(R.id.action_seek_boost, PlayerUI.BUTTON_ON);

        assertFalse(mData.isSeekBoostEnabled());
        assertEquals(PlayerUI.BUTTON_OFF, mController.seekBoostButtonState());
    }

    @Test
    public void greenKey_togglesTheFastSeek() {
        assertTrue(mController.onKeyDown(KeyEvent.KEYCODE_PROG_GREEN));
        assertTrue(mData.isSeekBoostEnabled());
        assertEquals(PlayerUI.BUTTON_ON, mController.seekBoostButtonState());

        assertTrue(mController.onKeyDown(KeyEvent.KEYCODE_PROG_GREEN));
        assertFalse(mData.isSeekBoostEnabled());
        assertEquals(PlayerUI.BUTTON_OFF, mController.seekBoostButtonState());
    }

    @Test
    public void greenKey_withNoPlayerIsNotUsed() {
        TestPlayerUIController controller = new TestPlayerUIController(false);
        controller.attach(mContext);

        assertFalse(controller.onKeyDown(KeyEvent.KEYCODE_PROG_GREEN));
        assertFalse(mData.isSeekBoostEnabled());
    }

    @Test
    public void anExpiredFastSeek_putsTheButtonBackOff() throws Exception {
        mData.setSeekBoostEnabled(true);
        mController.forgetButtonState();
        ageTheTouch(PlayerData.SEEK_BOOST_IDLE_MS + 1);

        mController.onControlsShown(true);

        assertFalse(mData.isSeekBoostEnabled());
        assertEquals(PlayerUI.BUTTON_OFF, mController.seekBoostButtonState());
    }

    @Test
    public void aFastSeekStillWithinTheIdleLimit_staysOnTheButton() {
        mData.setSeekBoostEnabled(true);
        mController.forgetButtonState();

        mController.onControlsShown(true);

        assertTrue(mData.isSeekBoostEnabled());
        assertEquals(PlayerUI.BUTTON_ON, mController.seekBoostButtonState());
    }

    @Test
    public void metadataOfTheSameVideo_keepsTheButtonInStepWithTheFastSeek() {
        mData.setSeekBoostEnabled(true);
        mController.forgetButtonState();

        mController.onMetadata(metadata());

        assertTrue(mData.isSeekBoostEnabled());
        assertEquals(PlayerUI.BUTTON_ON, mController.seekBoostButtonState());
    }

    @Test
    public void anotherVideo_turnsTheFastSeekAndItsButtonOff() {
        mData.setSeekBoostEnabled(true);

        Video video = new Video();
        video.videoId = "abcdefghijk";

        mController.onNewVideo(video);

        assertFalse(mData.isSeekBoostEnabled());
        assertEquals(PlayerUI.BUTTON_OFF, mController.seekBoostButtonState());
    }

    @Test
    public void viewDestroyed_turnsTheFastSeekOff() {
        mData.setSeekBoostEnabled(true);

        mController.onViewDestroyed();

        assertFalse(mData.isSeekBoostEnabled());
    }

    /** Ages the last seek of the fast seek, so its idle limit is past. */
    private void ageTheTouch(long msAgo) throws Exception {
        Field field = PlayerData.class.getDeclaredField("mSeekBoostTouchedMs");
        field.setAccessible(true);
        field.setLong(mData, System.currentTimeMillis() - msAgo);
    }

    /** A metadata of nothing in particular: the test only reads the fast seek button out of it. */
    private static MediaItemMetadata metadata() {
        return (MediaItemMetadata) Proxy.newProxyInstance(MediaItemMetadata.class.getClassLoader(),
                new Class<?>[]{MediaItemMetadata.class}, (proxy, method, args) -> {
                    Class<?> type = method.getReturnType();

                    if (type == boolean.class) {
                        return false;
                    }
                    if (type == int.class) {
                        return 0;
                    }
                    if (type == long.class) {
                        return 0L;
                    }

                    return null;
                });
    }

    /**
     * A controller of one player view, recording the state written to the fast seek button.
     */
    private class TestPlayerUIController extends PlayerUIController {
        private final boolean mHasPlayer;
        private int mSeekBoostState = Integer.MIN_VALUE;
        private final PlaybackView mPlayer = (PlaybackView) Proxy.newProxyInstance(PlaybackView.class.getClassLoader(),
                new Class<?>[]{PlaybackView.class}, (proxy, method, args) -> {
                    if ("setButtonState".equals(method.getName()) && (int) args[0] == R.id.action_seek_boost) {
                        mSeekBoostState = (int) args[1];
                    }

                    Class<?> type = method.getReturnType();

                    if (type == boolean.class) {
                        return false;
                    }
                    if (type == int.class) {
                        return 0;
                    }
                    if (type == long.class) {
                        return 0L;
                    }
                    if (type == float.class) {
                        return 0f;
                    }

                    return null;
                });

        TestPlayerUIController(boolean hasPlayer) {
            mHasPlayer = hasPlayer;
        }

        void attach(Context context) {
            setAltContext(context);
        }

        @Override
        public PlaybackView getPlayer() {
            return mHasPlayer ? mPlayer : null;
        }

        int seekBoostButtonState() {
            return mSeekBoostState;
        }

        void forgetButtonState() {
            mSeekBoostState = Integer.MIN_VALUE;
        }
    }
}