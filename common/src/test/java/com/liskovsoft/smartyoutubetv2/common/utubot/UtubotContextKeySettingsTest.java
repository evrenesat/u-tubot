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
    public void theToggledChoicesAreOnByDefault() {
        assertEquals(ContextKeys.DEFAULT_KEYS, mSettings.getContextMenuKeys());
    }

    @Test
    public void aSavedSelectionIsReadBack() {
        Set<Integer> keys = new HashSet<>(Arrays.asList(KeyEvent.KEYCODE_PROG_YELLOW));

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
    public void alwaysOnKeysAreNotStoredAsSettings() {
        mSettings.setContextMenuKeys(new HashSet<>(Arrays.asList(KeyEvent.KEYCODE_MENU, KeyEvent.KEYCODE_TV_CONTENTS_MENU)));

        assertTrue(mSettings.getContextMenuKeys().isEmpty());
    }

    @Test
    public void aLearnedKeyIsStoredAndReadBack() {
        Set<Integer> keys = new HashSet<>(ContextKeys.DEFAULT_KEYS);
        keys.add(KeyEvent.KEYCODE_BUTTON_1);

        mSettings.setContextMenuKeys(keys);

        assertEquals(keys, mSettings.getContextMenuKeys());
        assertEquals(Arrays.asList(KeyEvent.KEYCODE_BUTTON_1), ContextKeys.learned(mSettings.getContextMenuKeys()));
    }

    @Test
    public void aLearnedKeyThatIsNotValidIsDroppedWhenReadBack() {
        mSettings.setContextMenuKeys(new HashSet<>(Arrays.asList(KeyEvent.KEYCODE_BUTTON_1, KeyEvent.KEYCODE_BACK)));

        assertEquals(new HashSet<>(Arrays.asList(KeyEvent.KEYCODE_BUTTON_1)), mSettings.getContextMenuKeys());
    }

    @Test
    public void removingALearnedKeyKeepsTheOthers() {
        Set<Integer> keys = new HashSet<>(Arrays.asList(KeyEvent.KEYCODE_BUTTON_1, KeyEvent.KEYCODE_BUTTON_2, KeyEvent.KEYCODE_PROG_GREEN));
        mSettings.setContextMenuKeys(keys);

        keys.remove(KeyEvent.KEYCODE_BUTTON_1);
        mSettings.setContextMenuKeys(keys);

        assertEquals(new HashSet<>(Arrays.asList(KeyEvent.KEYCODE_BUTTON_2, KeyEvent.KEYCODE_PROG_GREEN)), mSettings.getContextMenuKeys());
    }

    @Test
    public void theSettingsRowShowsHowManyKeysAreOn() {
        assertEquals("6 on", UtubotSettingsPresenter.formatContextKeys(mActivity, ContextKeys.DEFAULT_KEYS));
        assertEquals("4 on", UtubotSettingsPresenter.formatContextKeys(mActivity, new HashSet<>()));
        assertEquals("5 on", UtubotSettingsPresenter.formatContextKeys(mActivity,
                new HashSet<>(Arrays.asList(KeyEvent.KEYCODE_BUTTON_1))));
    }

    @Test
    public void everyChoiceHasItsOwnName() {
        Set<String> names = new HashSet<>();

        for (int keyCode : ContextKeys.CHOICES) {
            names.add(UtubotSettingsPresenter.contextKeyName(mActivity, keyCode));
        }

        for (int keyCode : ContextKeys.ALWAYS_ON) {
            names.add(UtubotSettingsPresenter.contextKeyName(mActivity, keyCode));
        }

        assertEquals(ContextKeys.CHOICES.size() + ContextKeys.ALWAYS_ON.size(), names.size());
        assertTrue(names.contains(mActivity.getString(R.string.utubot_context_key_list)));
        assertFalse(names.contains(""));
    }

    @Test
    public void aLearnedKeyIsNamedByItsCode() {
        String name = UtubotSettingsPresenter.contextKeyName(mActivity, KeyEvent.KEYCODE_BUTTON_1);

        assertTrue(name.contains(String.valueOf(KeyEvent.KEYCODE_BUTTON_1)));
    }
}
