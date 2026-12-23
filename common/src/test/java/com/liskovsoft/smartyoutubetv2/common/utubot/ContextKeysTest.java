package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.view.KeyEvent;

import org.junit.Test;

import java.util.Arrays;
import java.util.Collections;
import java.util.HashSet;
import java.util.Set;

import static com.liskovsoft.smartyoutubetv2.common.utubot.ContextKeys.Result;
import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

public class ContextKeysTest {
    @Test
    public void theMenuKeysAreAlwaysOnAndTheColourKeysAreToggled() {
        assertEquals(4, ContextKeys.ALWAYS_ON.size());
        assertTrue(ContextKeys.ALWAYS_ON.contains(KeyEvent.KEYCODE_TV_CONTENTS_MENU));
        assertTrue(ContextKeys.ALWAYS_ON.contains(KeyEvent.KEYCODE_MENU));
        assertTrue(ContextKeys.ALWAYS_ON.contains(KeyEvent.KEYCODE_TV_MEDIA_CONTEXT_MENU));
        assertTrue(ContextKeys.ALWAYS_ON.contains(KeyEvent.KEYCODE_INFO));
        assertEquals(Arrays.asList(KeyEvent.KEYCODE_PROG_YELLOW, KeyEvent.KEYCODE_PROG_GREEN), ContextKeys.CHOICES);
        assertEquals(new HashSet<>(ContextKeys.CHOICES), ContextKeys.DEFAULT_KEYS);
    }

    @Test
    public void alwaysOnKeysOpenTheMenuWhateverTheSettings() {
        assertTrue(ContextKeys.isContextMenuKey(256, Collections.emptySet()));
        assertTrue(ContextKeys.isContextMenuKey(82, null));
        assertTrue(ContextKeys.isContextMenuKey(KeyEvent.KEYCODE_INFO, Collections.emptySet()));
    }

    @Test
    public void aToggledKeyIsOnlyAContextMenuKeyWhenEnabled() {
        Set<Integer> enabled = new HashSet<>(ContextKeys.DEFAULT_KEYS);
        enabled.remove(185);

        assertFalse(ContextKeys.isContextMenuKey(185, enabled));
        assertTrue(ContextKeys.isContextMenuKey(184, enabled));
        assertFalse(ContextKeys.isContextMenuKey(184, Collections.emptySet()));
        assertFalse(ContextKeys.isContextMenuKey(185, null));
    }

    @Test
    public void redBlueAndNavigationAreNeverContextKeys() {
        Set<Integer> stored = new HashSet<>(Arrays.asList(KeyEvent.KEYCODE_PROG_RED, KeyEvent.KEYCODE_PROG_BLUE,
                KeyEvent.KEYCODE_DPAD_CENTER, KeyEvent.KEYCODE_BACK, KeyEvent.KEYCODE_HOME, KeyEvent.KEYCODE_VOLUME_UP,
                KeyEvent.KEYCODE_POWER, KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE, KeyEvent.KEYCODE_ENTER, KeyEvent.KEYCODE_A));

        for (int keyCode : stored) {
            assertFalse(keyCode + " is a context key", ContextKeys.isContextMenuKey(keyCode, stored));
            assertFalse(keyCode + " is valid", ContextKeys.isValidContextKey(keyCode));
        }
    }

    @Test
    public void aLearnedKeyIsAContextMenuKeyWhenEnabled() {
        Set<Integer> enabled = new HashSet<>(Arrays.asList(KeyEvent.KEYCODE_BUTTON_1));

        assertTrue(ContextKeys.isValidContextKey(KeyEvent.KEYCODE_BUTTON_1));
        assertTrue(ContextKeys.isContextMenuKey(KeyEvent.KEYCODE_BUTTON_1, enabled));
        assertFalse(ContextKeys.isContextMenuKey(KeyEvent.KEYCODE_BUTTON_2, enabled));
    }

    @Test
    public void aPressOpensTheMenu() {
        assertEquals(Result.OPEN, ContextKeys.resolve(185, KeyEvent.ACTION_DOWN, 0, ContextKeys.DEFAULT_KEYS));
        assertEquals(Result.OPEN, ContextKeys.resolve(256, KeyEvent.ACTION_DOWN, 0, Collections.emptySet()));
    }

    @Test
    public void aRepeatOfAnEnabledKeyOpensNothingAgain() {
        assertEquals(Result.CONSUME, ContextKeys.resolve(185, KeyEvent.ACTION_DOWN, 1, ContextKeys.DEFAULT_KEYS));
        assertEquals(Result.CONSUME, ContextKeys.resolve(185, KeyEvent.ACTION_DOWN, 7, ContextKeys.DEFAULT_KEYS));
        assertEquals(Result.CONSUME, ContextKeys.resolve(256, KeyEvent.ACTION_DOWN, 1, Collections.emptySet()));
    }

    @Test
    public void theReleaseOfAnEnabledKeyIsUsedWithoutOpeningTheMenu() {
        assertEquals(Result.CONSUME, ContextKeys.resolve(185, KeyEvent.ACTION_UP, 0, ContextKeys.DEFAULT_KEYS));
        assertEquals(Result.CONSUME, ContextKeys.resolve(256, KeyEvent.ACTION_UP, 0, Collections.emptySet()));
    }

    @Test
    public void aDisabledOrNonMenuKeyPassesOn() {
        assertEquals(Result.NONE, ContextKeys.resolve(KeyEvent.KEYCODE_PROG_RED, KeyEvent.ACTION_DOWN, 0, ContextKeys.DEFAULT_KEYS));
        assertEquals(Result.NONE, ContextKeys.resolve(185, KeyEvent.ACTION_DOWN, 0, Collections.emptySet()));
        assertEquals(Result.NONE, ContextKeys.resolve(KeyEvent.KEYCODE_DPAD_CENTER, KeyEvent.ACTION_DOWN, 0, ContextKeys.DEFAULT_KEYS));
    }

    @Test
    public void aPressUsesTheKeyOnlyWhenTheCardOpenedItsMenu() {
        assertTrue(ContextKeys.isUsed(Result.OPEN, true));
        assertFalse(ContextKeys.isUsed(Result.OPEN, false));
        assertTrue(ContextKeys.isUsed(Result.CONSUME, false));
        assertFalse(ContextKeys.isUsed(Result.NONE, true));
    }

    @Test
    public void validationAcceptsLearnableKeysAndRejectsTheReservedOnes() {
        assertTrue(ContextKeys.isValidContextKey(KeyEvent.KEYCODE_BUTTON_1));
        assertTrue(ContextKeys.isValidContextKey(KeyEvent.KEYCODE_TV_INPUT));
        assertTrue(ContextKeys.isValidContextKey(KeyEvent.KEYCODE_GUIDE));

        assertFalse(ContextKeys.isValidContextKey(KeyEvent.KEYCODE_UNKNOWN));
        assertFalse(ContextKeys.isValidContextKey(KeyEvent.KEYCODE_DPAD_UP));
        assertFalse(ContextKeys.isValidContextKey(KeyEvent.KEYCODE_DPAD_CENTER));
        assertFalse(ContextKeys.isValidContextKey(KeyEvent.KEYCODE_BACK));
        assertFalse(ContextKeys.isValidContextKey(KeyEvent.KEYCODE_HOME));
        assertFalse(ContextKeys.isValidContextKey(KeyEvent.KEYCODE_VOLUME_DOWN));
        assertFalse(ContextKeys.isValidContextKey(KeyEvent.KEYCODE_POWER));
        assertFalse(ContextKeys.isValidContextKey(KeyEvent.KEYCODE_MEDIA_NEXT));
        assertFalse(ContextKeys.isValidContextKey(KeyEvent.KEYCODE_ENTER));
        assertFalse(ContextKeys.isValidContextKey(KeyEvent.KEYCODE_5));
        assertFalse(ContextKeys.isValidContextKey(KeyEvent.KEYCODE_Q));
        assertFalse(ContextKeys.isValidContextKey(KeyEvent.KEYCODE_NUMPAD_4));
        assertFalse(ContextKeys.isValidContextKey(KeyEvent.KEYCODE_PROG_RED));
    }

    @Test
    public void aCheapCheckSkipsTheDPadAndLetters() {
        assertFalse(ContextKeys.mayBeContextKey(KeyEvent.KEYCODE_DPAD_LEFT));
        assertFalse(ContextKeys.mayBeContextKey(KeyEvent.KEYCODE_A));
        assertTrue(ContextKeys.mayBeContextKey(KeyEvent.KEYCODE_MENU));
        assertTrue(ContextKeys.mayBeContextKey(KeyEvent.KEYCODE_BUTTON_1));
    }

    @Test
    public void orderedFollowsTheChoicesOrder() {
        Set<Integer> enabled = new HashSet<>(Arrays.asList(184, 185, 82));

        assertEquals(Arrays.asList(185, 184), ContextKeys.ordered(enabled));
        assertTrue(ContextKeys.ordered(Collections.emptySet()).isEmpty());
    }

    @Test
    public void learnedKeysAreTheEnabledOnesThatAreNotChoicesOrAlwaysOn() {
        Set<Integer> enabled = new HashSet<>(Arrays.asList(KeyEvent.KEYCODE_BUTTON_2, KeyEvent.KEYCODE_BUTTON_1, 185, 82, KeyEvent.KEYCODE_BACK));

        assertEquals(Arrays.asList(KeyEvent.KEYCODE_BUTTON_1, KeyEvent.KEYCODE_BUTTON_2), ContextKeys.learned(enabled));
    }
}
