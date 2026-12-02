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
    public void everyDefaultKeyIsAContextMenuKey() {
        assertTrue(ContextKeys.isContextMenuKey(256, ContextKeys.DEFAULT_KEYS)); // KEYCODE_TV_CONTENTS_MENU, the LIST key
        assertTrue(ContextKeys.isContextMenuKey(82, ContextKeys.DEFAULT_KEYS)); // KEYCODE_MENU
        assertTrue(ContextKeys.isContextMenuKey(185, ContextKeys.DEFAULT_KEYS)); // KEYCODE_PROG_YELLOW
        assertTrue(ContextKeys.isContextMenuKey(184, ContextKeys.DEFAULT_KEYS)); // KEYCODE_PROG_GREEN
        assertTrue(ContextKeys.isContextMenuKey(257, ContextKeys.DEFAULT_KEYS)); // KEYCODE_TV_MEDIA_CONTEXT_MENU
        assertEquals(5, ContextKeys.DEFAULT_KEYS.size());
    }

    @Test
    public void redBlueAndInfoAreNotOffered() {
        assertFalse(ContextKeys.isContextMenuKey(KeyEvent.KEYCODE_PROG_RED, ContextKeys.DEFAULT_KEYS));
        assertFalse(ContextKeys.isContextMenuKey(KeyEvent.KEYCODE_PROG_BLUE, ContextKeys.DEFAULT_KEYS));
        assertFalse(ContextKeys.isContextMenuKey(KeyEvent.KEYCODE_INFO, ContextKeys.DEFAULT_KEYS));
        assertFalse(ContextKeys.CHOICES.contains(KeyEvent.KEYCODE_PROG_RED));
        assertFalse(ContextKeys.CHOICES.contains(KeyEvent.KEYCODE_PROG_BLUE));
        assertFalse(ContextKeys.CHOICES.contains(KeyEvent.KEYCODE_INFO));
    }

    @Test
    public void aNonMenuKeyIsNotAContextMenuKey() {
        assertFalse(ContextKeys.isContextMenuKey(KeyEvent.KEYCODE_DPAD_CENTER, ContextKeys.DEFAULT_KEYS));
        assertFalse(ContextKeys.isContextMenuKey(KeyEvent.KEYCODE_BACK, ContextKeys.DEFAULT_KEYS));
        assertFalse(ContextKeys.isContextMenuKey(KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE, ContextKeys.DEFAULT_KEYS));
    }

    @Test
    public void aDisabledKeyIsNotAContextMenuKey() {
        Set<Integer> enabled = new HashSet<>(ContextKeys.DEFAULT_KEYS);
        enabled.remove(185);

        assertFalse(ContextKeys.isContextMenuKey(185, enabled));
        assertTrue(ContextKeys.isContextMenuKey(184, enabled));
        assertFalse(ContextKeys.isContextMenuKey(256, Collections.emptySet()));
        assertFalse(ContextKeys.isContextMenuKey(256, null));
    }

    @Test
    public void aKeyOutsideTheChoicesIsNotEnabledEvenWhenStored() {
        Set<Integer> stored = new HashSet<>(Arrays.asList(KeyEvent.KEYCODE_PROG_RED));

        assertFalse(ContextKeys.isContextMenuKey(KeyEvent.KEYCODE_PROG_RED, stored));
    }

    @Test
    public void aPressOpensTheMenu() {
        assertEquals(Result.OPEN, ContextKeys.resolve(185, KeyEvent.ACTION_DOWN, 0, ContextKeys.DEFAULT_KEYS));
    }

    @Test
    public void aRepeatOfAnEnabledKeyOpensNothingAgain() {
        assertEquals(Result.CONSUME, ContextKeys.resolve(185, KeyEvent.ACTION_DOWN, 1, ContextKeys.DEFAULT_KEYS));
        assertEquals(Result.CONSUME, ContextKeys.resolve(185, KeyEvent.ACTION_DOWN, 7, ContextKeys.DEFAULT_KEYS));
    }

    @Test
    public void theReleaseOfAnEnabledKeyIsUsedWithoutOpeningTheMenu() {
        assertEquals(Result.CONSUME, ContextKeys.resolve(185, KeyEvent.ACTION_UP, 0, ContextKeys.DEFAULT_KEYS));
    }

    @Test
    public void aDisabledOrNonMenuKeyPassesOn() {
        assertEquals(Result.NONE, ContextKeys.resolve(KeyEvent.KEYCODE_PROG_RED, KeyEvent.ACTION_DOWN, 0, ContextKeys.DEFAULT_KEYS));
        assertEquals(Result.NONE, ContextKeys.resolve(185, KeyEvent.ACTION_DOWN, 0, Collections.emptySet()));
        assertEquals(Result.NONE, ContextKeys.resolve(KeyEvent.KEYCODE_DPAD_CENTER, KeyEvent.ACTION_DOWN, 0, ContextKeys.DEFAULT_KEYS));
    }

    @Test
    public void orderedFollowsTheChoicesOrder() {
        Set<Integer> enabled = new HashSet<>(Arrays.asList(185, 256, 82));

        assertEquals(Arrays.asList(256, 82, 185), ContextKeys.ordered(enabled));
        assertTrue(ContextKeys.ordered(Collections.emptySet()).isEmpty());
    }
}
