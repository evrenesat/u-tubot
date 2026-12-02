package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.view.KeyEvent;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;
import java.util.Set;

/**
 * The remote keys that open the context menu of the focused card, as a long press of OK does
 */
public final class ContextKeys {
    public enum Result {
        /** Not a context menu key, or not enabled: the key goes on */
        NONE,
        /** A press of an enabled key: open the menu of the focused card (the key is used when the card opens it) */
        OPEN,
        /** A repeat or the release of an enabled key: used, nothing to do */
        CONSUME
    }

    /** The keys offered in Settings → u·tubot → Remote, in list order */
    public static final List<Integer> CHOICES = Collections.unmodifiableList(Arrays.asList(
            KeyEvent.KEYCODE_TV_CONTENTS_MENU, // the LIST key of the remotes that have one
            KeyEvent.KEYCODE_MENU,
            KeyEvent.KEYCODE_PROG_YELLOW,
            KeyEvent.KEYCODE_PROG_GREEN,
            KeyEvent.KEYCODE_TV_MEDIA_CONTEXT_MENU));

    /** All of the choices are on by default. Red (TV functions), blue (TV functions) and INFO (u·tubot's Summary key) are never offered */
    public static final Set<Integer> DEFAULT_KEYS = Collections.unmodifiableSet(new java.util.HashSet<>(CHOICES));

    private ContextKeys() {
    }

    public static boolean isContextMenuKey(int keyCode, Set<Integer> enabledKeys) {
        return enabledKeys != null && enabledKeys.contains(keyCode) && CHOICES.contains(keyCode);
    }

    /**
     * @param action the key event's action, e.g. {@link KeyEvent#ACTION_DOWN}
     * @param repeatCount the key event's repeat count: only the first press of a key opens the menu
     */
    public static Result resolve(int keyCode, int action, int repeatCount, Set<Integer> enabledKeys) {
        if (!isContextMenuKey(keyCode, enabledKeys)) {
            return Result.NONE;
        }

        return action == KeyEvent.ACTION_DOWN && repeatCount == 0 ? Result.OPEN : Result.CONSUME;
    }

    /**
     * The keys that are enabled, in the order of {@link #CHOICES}
     */
    public static List<Integer> ordered(Set<Integer> enabledKeys) {
        List<Integer> keys = new ArrayList<>();

        for (int keyCode : CHOICES) {
            if (enabledKeys != null && enabledKeys.contains(keyCode)) {
                keys.add(keyCode);
            }
        }

        return keys;
    }
}
