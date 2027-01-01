package com.liskovsoft.smartyoutubetv2.tv.ui.modern.browse;

import android.app.Activity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.TextView;

import androidx.leanback.widget.Presenter;
import androidx.leanback.widget.PresenterSelector;
import androidx.leanback.widget.VerticalGridView;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.ConscryptMode;

import static org.junit.Assert.assertTrue;

/**
 * The grid's section message sits above the tiles (UTB-3996): the grid starts below the message, never behind it, and at the
 * top without one.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
@ConscryptMode(ConscryptMode.Mode.OFF)
public class ModernGridViewMessageTest {
    private static final PresenterSelector NO_PRESENTER = new PresenterSelector() {
        @Override
        public Presenter getPresenter(Object item) {
            return null;
        }
    };

    @Test
    public void theGridStartsBelowItsSectionMessage() {
        Activity activity = Robolectric.buildActivity(Activity.class).setup().get();
        ModernGridView view = new ModernGridView(activity, null, NO_PRESENTER);
        view.setMessage("text");
        view.measure(View.MeasureSpec.makeMeasureSpec(1920, View.MeasureSpec.EXACTLY),
                View.MeasureSpec.makeMeasureSpec(1080, View.MeasureSpec.EXACTLY));
        view.layout(0, 0, 1920, 1080);

        VerticalGridView grid = grid(view);
        TextView message = message(view);
        assertTrue("the grid's top is at or below the message", grid.getTop() >= message.getBottom());
    }

    @Test
    public void withoutAMessageTheGridStartsAtTheTop() {
        Activity activity = Robolectric.buildActivity(Activity.class).setup().get();
        ModernGridView view = new ModernGridView(activity, null, NO_PRESENTER);
        view.measure(View.MeasureSpec.makeMeasureSpec(1920, View.MeasureSpec.EXACTLY),
                View.MeasureSpec.makeMeasureSpec(1080, View.MeasureSpec.EXACTLY));
        view.layout(0, 0, 1920, 1080);

        assertTrue(grid(view).getTop() == 0);
    }

    private static VerticalGridView grid(ViewGroup root) {
        for (int i = 0; i < root.getChildCount(); i++) {
            View child = root.getChildAt(i);
            if (child instanceof VerticalGridView) {
                return (VerticalGridView) child;
            }
        }
        throw new AssertionError("no grid");
    }

    private static TextView message(ViewGroup root) {
        for (int i = 0; i < root.getChildCount(); i++) {
            View child = root.getChildAt(i);
            if (child instanceof TextView) {
                return (TextView) child;
            }
        }
        throw new AssertionError("no message");
    }
}
