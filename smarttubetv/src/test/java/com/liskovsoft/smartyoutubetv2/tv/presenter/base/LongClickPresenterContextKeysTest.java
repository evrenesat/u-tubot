package com.liskovsoft.smartyoutubetv2.tv.presenter.base;

import android.app.Application;
import android.content.Context;
import android.view.KeyEvent;
import android.view.View;
import android.view.ViewGroup;
import android.widget.FrameLayout;

import androidx.leanback.widget.Presenter;

import com.liskovsoft.smartyoutubetv2.common.utubot.ContextKeys;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotSettings;

import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.ConscryptMode;

import java.util.ArrayList;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

/**
 * The card's own key listener: a remote key that Settings → u·tubot → Remote turns on opens the menu of the card whatever the
 * "OK button long press disabled" setting says, once per press, and leaves the D-pad and the letters alone.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 33, application = Application.class)
// The app's Conscrypt has no native library here, and no TLS is used
@ConscryptMode(ConscryptMode.Mode.OFF)
public class LongClickPresenterContextKeysTest {
    private static final Object ITEM = new Object();
    private View mView;
    private final List<Object> mOpened = new ArrayList<>();

    private static final class TestPresenter extends LongClickPresenter {
        @Override
        public ViewHolder onCreateViewHolder(ViewGroup parent) {
            return null;
        }
    }

    @Before
    public void setUp() {
        Context context = RuntimeEnvironment.getApplication();
        UtubotSettings.instance(context).setContextMenuKeys(new HashSet<>(ContextKeys.DEFAULT_KEYS));

        mView = new View(context);
        mView.setFocusable(true);
        // A card in a grid: a key reaches it through its parent
        new FrameLayout(context).addView(mView);

        bindWithAListener();
    }

    private void bindWithAListener() {
        LongClickPresenter presenter = new TestPresenter();
        presenter.setOnItemViewLongPressedListener((holder, item) -> mOpened.add(item));
        presenter.onBindViewHolder(new Presenter.ViewHolder(mView), ITEM);
    }

    private void bindWithoutAListener() {
        new TestPresenter().onBindViewHolder(new Presenter.ViewHolder(mView), ITEM);
    }

    private void press(int action, int keyCode, int repeatCount) {
        mView.dispatchKeyEvent(new KeyEvent(0L, 0L, action, keyCode, repeatCount, 0, 0, 0, 0, 0));
    }

    private void press(int keyCode) {
        press(KeyEvent.ACTION_DOWN, keyCode, 0);
    }

    private boolean dispatch(int action, int keyCode) {
        return mView.dispatchKeyEvent(new KeyEvent(0L, 0L, action, keyCode, 0, 0, 0, 0, 0, 0));
    }

    @Test
    public void aYellowPressOpensTheMenuOnce() {
        press(KeyEvent.KEYCODE_PROG_YELLOW);
        assertEquals(1, mOpened.size());

        // The rest of a held key and its release open nothing again
        press(KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_PROG_YELLOW, 1);
        press(KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_PROG_YELLOW, 2);
        press(KeyEvent.ACTION_UP, KeyEvent.KEYCODE_PROG_YELLOW, 0);
        assertEquals(1, mOpened.size());
    }

    @Test
    public void aSwitchedOffYellowDoesNothing() {
        UtubotSettings.instance(mView.getContext()).setContextMenuKeys(Collections.emptySet());

        press(KeyEvent.KEYCODE_PROG_YELLOW);

        assertTrue(mOpened.isEmpty());
    }

    @Test
    public void aDPadKeyDoesNothing() {
        press(KeyEvent.KEYCODE_DPAD_CENTER);
        press(KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_DPAD_UP, 0);

        assertTrue(mOpened.isEmpty());
    }

    @Test
    public void listAndMenuOpenWhateverTheSettings() {
        UtubotSettings.instance(mView.getContext()).setContextMenuKeys(Collections.emptySet());

        press(KeyEvent.KEYCODE_TV_CONTENTS_MENU);
        press(KeyEvent.KEYCODE_MENU);

        assertEquals(2, mOpened.size());
    }

    @Test
    public void aKeyWithoutAListenerDoesNothing() {
        bindWithoutAListener();

        press(KeyEvent.KEYCODE_PROG_YELLOW);

        assertTrue(mOpened.isEmpty());
    }

    @Test
    public void theListenerAlwaysReturnsFalseSoTheDPadKeepsWorking() {
        // The card's listener never takes a key: the D-pad keeps moving the focus and a letter keeps typing
        assertFalse("the D-pad is not used here", dispatch(KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_DPAD_UP));
        assertFalse("a letter is not used here", dispatch(KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_A));
        assertFalse("the menu key opens the menu and is not used", dispatch(KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_MENU));
        assertEquals("and it did open it", 1, mOpened.size());
    }
}