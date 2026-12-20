package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.app.Activity;
import android.content.Context;
import android.view.View;
import android.view.ViewGroup;
import android.widget.TextView;

import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.views.PlaybackView;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.Cut;

import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import java.lang.reflect.Field;
import java.lang.reflect.Proxy;
import java.util.Arrays;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

/**
 * The "Cut: name" chip over the video: it belongs to the controls, so it shows only while the controls overlay is up and the
 * cut indicator setting is on (UTB-1254). The chip is the TextView the controller attaches to the activity's content view.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotCutChipTest {
    private static final String VIDEO = "Lqig_Ui9Hh0";

    private Activity mActivity;
    private UtubotSettings mSettings;
    private ChipCutController mController;

    @Before
    public void setUp() throws Exception {
        mActivity = Robolectric.buildActivity(Activity.class).setup().get();
        mSettings = UtubotSettings.instance(mActivity);
        StoredSettings.cleared(mSettings).commit();

        mController = new ChipCutController();
        mController.attach(mActivity);
    }

    @After
    public void tearDown() {
        UtubotCutSeekBar.setCut(null, null);
        mSettings.setCutIndicatorEnabled(true);
    }

    /**
     * The default: the indicator is on, so the chip follows the controls alone
     */
    @Test
    public void theCutIndicatorIsOnByDefault() {
        assertTrue(mSettings.isCutIndicatorEnabled());
    }

    /**
     * What the screen shows today, pinned: a cut plays and the controls are hidden, so no chip sits over the video
     */
    @Test
    public void applyingACutWithTheControlsHiddenLeavesNoChip() {
        applyCut();

        assertNull(chipView());
    }

    /**
     * With the controls up the chip shows with the cut's name, and it comes back when the controls are shown again
     */
    @Test
    public void theChipShowsWithTheControlsAndComesBackWhenTheyAreShownAgain() {
        applyCut();
        mController.showOverlay(true);

        mController.onControlsShown(true);
        assertEquals(chipText(), chipView().getText().toString());
        assertEquals(View.VISIBLE, chipView().getVisibility());

        mController.showOverlay(false);
        mController.onControlsShown(false);
        assertEquals(View.GONE, chipView().getVisibility());

        mController.showOverlay(true);
        mController.onControlsShown(true);
        assertEquals(View.VISIBLE, chipView().getVisibility());
    }

    /**
     * Applying a cut with the controls up shows the chip at once (the apply path reads the player's own flag)
     */
    @Test
    public void applyingACutWithTheControlsUpShowsTheChip() {
        applyCut(true);

        assertEquals(View.VISIBLE, chipView().getVisibility());
    }

    /**
     * The callback's argument wins over the player's flag: a cut chip never stays over the video when the controls are told hidden,
     * even if the player's flag has not caught up yet
     */
    @Test
    public void onControlsShownFalseHidesTheChipEvenWhenTheFlagStillSaysShown() {
        applyCut();
        mController.showOverlay(true);
        mController.onControlsShown(true);
        assertEquals(View.VISIBLE, chipView().getVisibility());

        mController.onControlsShown(false); // the overlay flag is left up on purpose
        assertEquals(View.GONE, chipView().getVisibility());
    }

    /**
     * With the setting off the chip never appears, even with the controls up
     */
    @Test
    public void theSettingOffKeepsTheChipAway() {
        mSettings.setCutIndicatorEnabled(false);
        applyCut(true); // the controls are up when the cut applies

        assertNull(chipView());

        mController.onControlsShown(true);
        assertNull(chipView());
    }

    /**
     * Turning the setting off while the chip shows hides it at once: the settings write refreshes the chip (UTB-1254 review)
     */
    @Test
    public void turningTheSettingOffWhileTheChipShowsHidesItAtOnce() {
        applyCut(true);
        mController.onControlsShown(true);
        assertEquals(View.VISIBLE, chipView().getVisibility());

        mSettings.setCutIndicatorEnabled(false);
        mController.refreshCutChip();
        assertEquals(View.GONE, chipView().getVisibility());

        mSettings.setCutIndicatorEnabled(true);
        mController.refreshCutChip();
        assertEquals(View.VISIBLE, chipView().getVisibility());
    }

    private void applyCut() {
        applyCut(false);
    }

    private void applyCut(boolean overlayShown) {
        mController.open(video(VIDEO), 240_000);
        mController.showOverlay(overlayShown);
        Cut cut = cut(VIDEO);
        cut.label = "No filler";
        cut.durationMs = 240_000;
        cut.keptMs = 210_000;
        cut.skipRangesMs = Arrays.asList(new long[]{100_000, 150_000});
        assertTrue(mController.toggle(cut));
    }

    private String chipText() {
        return mActivity.getString(R.string.utubot_cut_chip, "No filler");
    }

    /**
     * The chip TextView over the content view, null when it was never created
     */
    private TextView chipView() {
        ViewGroup content = mActivity.findViewById(android.R.id.content);

        for (int i = 0; i < content.getChildCount(); i++) {
            View child = content.getChildAt(i);

            if (child instanceof TextView && chipText().contentEquals(((TextView) child).getText())) {
                return (TextView) child;
            }
        }

        return null;
    }

    private Video video(String id) {
        Video video = new Video();
        video.videoId = id;
        return video;
    }

    private Cut cut(String videoId) {
        Cut cut = new Cut();
        cut.videoId = videoId;
        return cut;
    }

    /**
     * The controller with a fake player of this test's length, position and overlay flag, like the engine tests' controller
     */
    private static final class ChipCutController extends UtubotCutController {
        private Video mVideo;
        private PlaybackView mPlayer;
        private long mDurationMs;
        private long mPositionMs;
        private boolean mOverlayShown;

        void attach(Context context) {
            setAltContext(context);
        }

        void open(Video video, long durationMs) {
            mVideo = video;

            try {
                Field field = UtubotCutController.class.getDeclaredField("mVideo");
                field.setAccessible(true);
                field.set(this, video);
            } catch (ReflectiveOperationException e) {
                throw new AssertionError(e);
            }

            mDurationMs = durationMs;
            mPositionMs = 0;
            mOverlayShown = false;
            mPlayer = player();
        }

        void showOverlay(boolean shown) {
            mOverlayShown = shown;
        }

        @Override
        public Video getVideo() {
            return mVideo;
        }

        @Override
        public PlaybackView getPlayer() {
            return mPlayer;
        }

        private PlaybackView player() {
            return (PlaybackView) Proxy.newProxyInstance(PlaybackView.class.getClassLoader(), new Class<?>[]{PlaybackView.class},
                    (proxy, method, args) -> {
                        if ("getDurationMs".equals(method.getName())) {
                            return mDurationMs;
                        }

                        if ("isEngineInitialized".equals(method.getName())) {
                            return true;
                        }

                        if ("getPositionMs".equals(method.getName())) {
                            return mPositionMs;
                        }

                        if ("setPositionMs".equals(method.getName())) {
                            mPositionMs = (long) args[0];
                            return null;
                        }

                        if ("isOverlayShown".equals(method.getName())) {
                            return mOverlayShown;
                        }

                        Class<?> type = method.getReturnType();

                        if (type == boolean.class) {
                            return false;
                        } else if (type == int.class) {
                            return 0;
                        } else if (type == long.class) {
                            return 0L;
                        } else if (type == float.class) {
                            return 0f;
                        }

                        return null;
                    });
        }
    }
}