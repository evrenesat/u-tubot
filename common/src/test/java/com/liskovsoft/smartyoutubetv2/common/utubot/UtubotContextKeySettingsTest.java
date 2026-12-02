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

import java.util.Arrays;
import java.util.HashSet;
import java.util.Set;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotContextKeySettingsTest {
    private Activity mActivity;
    private UtubotSettings mSettings;

    @Before
    public void setUp() {
        mActivity = Robolectric.buildActivity(Activity.class).setup().get();
        mSettings = UtubotSettings.instance(mActivity);
        StoredSettings.cleared(mSettings).commit();
    }

    @Test
    public void allTheChoicesAreOnByDefault() {
        assertEquals(ContextKeys.DEFAULT_KEYS, mSettings.getContextMenuKeys());
    }

    @Test
    public void aSavedSelectionIsReadBack() {
        Set<Integer> keys = new HashSet<>(Arrays.asList(KeyEvent.KEYCODE_PROG_YELLOW, KeyEvent.KEYCODE_MENU));

        mSettings.setContextMenuKeys(keys);

        assertEquals(keys, mSettings.getContextMenuKeys());
    }

    @Test
    public void anEmptySelectionStaysEmptyAndDoesNotFallBackToTheDefault() {
        mSettings.setContextMenuKeys(new HashSet<>());

        assertTrue(mSettings.getContextMenuKeys().isEmpty());
    }

    @Test
    public void redBlueAndInfoAreNeverStored() {
        Set<Integer> keys = new HashSet<>(Arrays.asList(KeyEvent.KEYCODE_PROG_RED, KeyEvent.KEYCODE_PROG_BLUE, KeyEvent.KEYCODE_INFO,
                KeyEvent.KEYCODE_PROG_GREEN));

        mSettings.setContextMenuKeys(keys);

        assertEquals(new HashSet<>(Arrays.asList(KeyEvent.KEYCODE_PROG_GREEN)), mSettings.getContextMenuKeys());
    }

    @Test
    public void theSettingsRowShowsHowManyKeysAreOn() {
        assertEquals("5 / 5", UtubotSettingsPresenter.formatContextKeys(mActivity, ContextKeys.DEFAULT_KEYS));
        assertEquals("1 / 5", UtubotSettingsPresenter.formatContextKeys(mActivity,
                new HashSet<>(Arrays.asList(KeyEvent.KEYCODE_MENU))));
    }

    @Test
    public void everyChoiceHasItsOwnName() {
        Set<String> names = new HashSet<>();

        for (int keyCode : ContextKeys.CHOICES) {
            names.add(UtubotSettingsPresenter.contextKeyName(mActivity, keyCode));
        }

        assertEquals(ContextKeys.CHOICES.size(), names.size());
        assertTrue(names.contains(mActivity.getString(R.string.utubot_context_key_list)));
        assertFalse(names.contains(""));
    }
}
