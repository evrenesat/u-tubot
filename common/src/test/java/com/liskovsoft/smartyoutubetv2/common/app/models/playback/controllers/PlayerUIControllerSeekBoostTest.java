package com.liskovsoft.smartyoutubetv2.common.app.models.playback.controllers;

import android.content.Context;
import android.view.KeyEvent;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.views.PlaybackView;
import com.liskovsoft.smartyoutubetv2.common.prefs.PlayerData;

import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import java.lang.reflect.Proxy;

import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

/**
 * The green key switches the fast seek on and off while the player is open, and the fast seek never outlives a video.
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
    public void greenKey_togglesTheFastSeek() {
        assertTrue(mController.onKeyDown(KeyEvent.KEYCODE_PROG_GREEN));
        assertTrue(mData.isSeekBoostEnabled());

        assertTrue(mController.onKeyDown(KeyEvent.KEYCODE_PROG_GREEN));
        assertFalse(mData.isSeekBoostEnabled());
    }

    @Test
    public void greenKey_withNoPlayerIsNotUsed() {
        TestPlayerUIController controller = new TestPlayerUIController(false);
        controller.attach(mContext);

        assertFalse(controller.onKeyDown(KeyEvent.KEYCODE_PROG_GREEN));
        assertFalse(mData.isSeekBoostEnabled());
    }

    @Test
    public void anotherVideo_turnsTheFastSeekOff() {
        mData.setSeekBoostEnabled(true);

        Video video = new Video();
        video.videoId = "abcdefghijk";

        mController.onNewVideo(video);

        assertFalse(mData.isSeekBoostEnabled());
    }

    @Test
    public void viewDestroyed_turnsTheFastSeekOff() {
        mData.setSeekBoostEnabled(true);

        mController.onViewDestroyed();

        assertFalse(mData.isSeekBoostEnabled());
    }

    /**
     * A controller of one player view: the player is a stand-in that answers with the defaults, or none at all.
     */
    private class TestPlayerUIController extends PlayerUIController {
        private final boolean mHasPlayer;
        private final PlaybackView mPlayer = (PlaybackView) Proxy.newProxyInstance(PlaybackView.class.getClassLoader(),
                new Class<?>[]{PlaybackView.class}, (proxy, method, args) -> {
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
    }
}