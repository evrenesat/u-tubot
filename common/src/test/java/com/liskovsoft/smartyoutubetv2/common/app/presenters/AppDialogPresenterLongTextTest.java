package com.liskovsoft.smartyoutubetv2.common.app.presenters;

import android.app.Activity;

import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.OptionCategory;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.OptionItem;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.UiOptionItem;
import com.liskovsoft.smartyoutubetv2.common.app.views.AppDialogView;

import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;
import org.robolectric.android.controller.ActivityController;

import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertSame;

/**
 * The text of a long text row of the dialog shown is set in place, the list is not rebuilt: the remote key tester shows the
 * keys as they come and its "Use this key for the menu" button stays reachable
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class AppDialogPresenterLongTextTest {
    /**
     * An activity, as a presenter only keeps a view of a live one
     */
    public static final class FakeDialogView extends Activity implements AppDialogView {
        OptionItem item;
        CharSequence text;
        int shown;

        @Override
        public void show(List<OptionCategory> categories, CharSequence title, boolean isExpandable, boolean isTransparent,
                         boolean isOverlay, int id) {
            shown++;
        }

        @Override
        public void updateLongText(OptionItem item, CharSequence text) {
            this.item = item;
            this.text = text;
        }

        @Override public void finish() { }
        @Override public void goBack() { }
        @Override public void clearBackstack() { }
        @Override public boolean canGoBack() { return false; }
        @Override public boolean isShown() { return true; }
        @Override public boolean isTransparent() { return false; }
        @Override public boolean isOverlay() { return false; }
        @Override public boolean isPaused() { return false; }
        @Override public int getViewId() { return 0; }
    }

    private ActivityController<FakeDialogView> mController;
    private FakeDialogView mView;

    @Before
    public void setUp() {
        mController = Robolectric.buildActivity(FakeDialogView.class).setup();
        mView = mController.get();
        AppDialogPresenter.instance(mView).setView(mView);
    }

    @After
    public void tearDown() {
        // The presenter is a singleton: it keeps no view of a destroyed screen
        if (mController != null) {
            mController.pause().stop().destroy();
        }
    }

    @Test
    public void theTextOfALongTextRowGoesToTheView() {
        OptionItem keys = UiOptionItem.from("No key yet");

        AppDialogPresenter.instance(mView).updateLongText(keys, "KEYCODE_PROG_YELLOW 185  down  repeat 0");

        assertSame(keys, mView.item);
        assertEquals("KEYCODE_PROG_YELLOW 185  down  repeat 0", mView.text.toString());
    }

    @Test
    public void noViewNoText() {
        AppDialogPresenter presenter = new AppDialogPresenter(mView);

        presenter.updateLongText(UiOptionItem.from("No key yet"), "KEYCODE_BACK 4  down  repeat 0");
    }
}