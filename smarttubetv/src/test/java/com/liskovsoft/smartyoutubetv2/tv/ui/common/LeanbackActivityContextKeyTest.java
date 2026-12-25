package com.liskovsoft.smartyoutubetv2.tv.ui.common;

import android.app.Application;
import android.content.Context;
import android.view.View;
import android.widget.EditText;
import android.widget.FrameLayout;

import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.ConscryptMode;

import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

/**
 * A remote key opens the menu of the focused card through the card's own long press handler: the key is used only when the card
 * handled it, and a text field keeps its long press (which selects text).
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 33, application = Application.class)
// The app's Conscrypt has no native library here, and no TLS is used
@ConscryptMode(ConscryptMode.Mode.OFF)
public class LeanbackActivityContextKeyTest {
    private Context mContext;
    private FrameLayout mCards;

    @Before
    public void setUp() {
        mContext = RuntimeEnvironment.getApplication();
        // A card in a grid: the focus is always a view with a parent
        mCards = new FrameLayout(mContext);
    }

    private View card(View view) {
        mCards.addView(view);
        return view;
    }

    @Test
    public void aViewWhoseLongClickReturnsTrueIsUsed() {
        View view = new View(mContext);
        view.setOnLongClickListener(v -> true);

        assertTrue(LeanbackActivity.openMenuOfView(card(view)));
    }

    @Test
    public void aViewWhoseLongClickReturnsFalseLeavesTheKeyUnused() {
        // The card has no handler, or the OK long press is switched off: the key goes on to the card's key listener
        View withoutAListener = card(new View(mContext));
        View thatRefuses = new View(mContext);
        thatRefuses.setOnLongClickListener(v -> false);

        assertFalse(LeanbackActivity.openMenuOfView(withoutAListener));
        assertFalse(LeanbackActivity.openMenuOfView(card(thatRefuses)));
    }

    @Test
    public void aTextFieldIsLeftAlone() {
        EditText field = new EditText(mContext);
        final boolean[] called = {false};
        field.setOnLongClickListener(v -> {
            called[0] = true;
            return true;
        });

        assertFalse(LeanbackActivity.openMenuOfView(card(field)));
        assertFalse(called[0]);
    }

    @Test
    public void noFocusIsFalse() {
        assertFalse(LeanbackActivity.openMenuOfView(null));
    }
}