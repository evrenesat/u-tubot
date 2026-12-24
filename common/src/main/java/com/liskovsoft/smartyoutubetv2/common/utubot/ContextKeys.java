package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.view.KeyEvent;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import java.util.TreeSet;

/**
 * The remote keys that open the context menu of the focused card, as a long press of OK does
 */
public final class ContextKeys {
    public enum Result {
        /** Not a context menu key, or not enabled: the key goes on */
        NONE,
        /** A press of an enabled key: open the menu of the focused card (the key is used only when the card opens it) */
        OPEN,
        /** A repeat or the release of an enabled key: used, nothing to do */
        CONSUME
    }

    /**
     * The keys that always open the menu: the LIST, menu and TV menu keys, and INFO — the ones the cards' own key
     * listener takes ({@code KeyHelpers.isMenuKey} in SharedModules is exactly these four).
     * <p>
     * INFO is also the u·tubot Summary key ({@link UtubotKeys#isSummaryKey}), so the precedence is: while the panel
     * mode is on and a card with a video has the focus the Summary view wins ({@code UtubotPanelController.handleKey}
     * takes the key before the activity), and only then does this list open the card's menu. A caller must therefore
     * ask the panel controller first; a test pinning that order belongs with the wiring.
     */
    public static final List<Integer> ALWAYS_ON = Collections.unmodifiableList(Arrays.asList(
            KeyEvent.KEYCODE_TV_CONTENTS_MENU, // the LIST key of the remotes that have one
            KeyEvent.KEYCODE_MENU,
            KeyEvent.KEYCODE_TV_MEDIA_CONTEXT_MENU,
            KeyEvent.KEYCODE_INFO));

    /** The keys Settings → u·tubot → Remote turns on and off, in list order. Red and blue are the TV's own functions */
    public static final List<Integer> CHOICES = Collections.unmodifiableList(Arrays.asList(
            KeyEvent.KEYCODE_PROG_YELLOW,
            KeyEvent.KEYCODE_PROG_GREEN));

    /** The toggled keys are on by default */
    public static final Set<Integer> DEFAULT_KEYS = Collections.unmodifiableSet(new HashSet<>(CHOICES));

    /** Keys the app or the TV needs for itself: they never open the menu, learned or not */
    private static final Set<Integer> BLOCKED_KEYS = Collections.unmodifiableSet(new HashSet<>(Arrays.asList(
            KeyEvent.KEYCODE_HOME, KeyEvent.KEYCODE_BACK, KeyEvent.KEYCODE_ENTER, KeyEvent.KEYCODE_NUMPAD_ENTER,
            KeyEvent.KEYCODE_ESCAPE, KeyEvent.KEYCODE_SEARCH, KeyEvent.KEYCODE_TAB, KeyEvent.KEYCODE_SPACE,
            KeyEvent.KEYCODE_DEL, KeyEvent.KEYCODE_FORWARD_DEL,
            KeyEvent.KEYCODE_DPAD_UP, KeyEvent.KEYCODE_DPAD_DOWN, KeyEvent.KEYCODE_DPAD_LEFT, KeyEvent.KEYCODE_DPAD_RIGHT,
            KeyEvent.KEYCODE_DPAD_CENTER, KeyEvent.KEYCODE_VOLUME_UP, KeyEvent.KEYCODE_VOLUME_DOWN, KeyEvent.KEYCODE_VOLUME_MUTE,
            KeyEvent.KEYCODE_MUTE, KeyEvent.KEYCODE_POWER, KeyEvent.KEYCODE_TV_POWER, KeyEvent.KEYCODE_SLEEP, KeyEvent.KEYCODE_WAKEUP,
            KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE, KeyEvent.KEYCODE_MEDIA_STOP, KeyEvent.KEYCODE_MEDIA_NEXT,
            KeyEvent.KEYCODE_MEDIA_PREVIOUS, KeyEvent.KEYCODE_MEDIA_REWIND, KeyEvent.KEYCODE_MEDIA_FAST_FORWARD,
            KeyEvent.KEYCODE_MEDIA_PLAY, KeyEvent.KEYCODE_MEDIA_PAUSE, KeyEvent.KEYCODE_MEDIA_CLOSE,
            KeyEvent.KEYCODE_MEDIA_EJECT, KeyEvent.KEYCODE_MEDIA_RECORD, KeyEvent.KEYCODE_MEDIA_AUDIO_TRACK,
            KeyEvent.KEYCODE_PROG_RED, KeyEvent.KEYCODE_PROG_BLUE)));

    private ContextKeys() {
    }

    /**
     * A key that may open the menu when the settings say so: a toggled choice, an always-on key, or a key the user learned.
     * Letters, digits and the other text keys are never learned, so typing keeps working.
     */
    public static boolean isValidContextKey(int keyCode) {
        return CHOICES.contains(keyCode) || ALWAYS_ON.contains(keyCode) || isLearnableKey(keyCode);
    }

    /**
     * A key Settings → Remote can learn: any key the app and the TV do not need for themselves
     */
    public static boolean isLearnableKey(int keyCode) {
        return keyCode > KeyEvent.KEYCODE_UNKNOWN && !BLOCKED_KEYS.contains(keyCode)
                && !(keyCode >= KeyEvent.KEYCODE_0 && keyCode <= KeyEvent.KEYCODE_9)
                && !(keyCode >= KeyEvent.KEYCODE_A && keyCode <= KeyEvent.KEYCODE_Z)
                && !(keyCode >= KeyEvent.KEYCODE_NUMPAD_0 && keyCode <= KeyEvent.KEYCODE_NUMPAD_9)
                && !(keyCode >= KeyEvent.KEYCODE_DPAD_UP && keyCode <= KeyEvent.KEYCODE_DPAD_CENTER)
                && !(keyCode >= KeyEvent.KEYCODE_VOLUME_UP && keyCode <= KeyEvent.KEYCODE_VOLUME_MUTE)
                && !(keyCode >= KeyEvent.KEYCODE_MEDIA_PLAY && keyCode <= KeyEvent.KEYCODE_MEDIA_RECORD);
    }

    /**
     * Whether the key opens the menu with these settings. INFO opens it only when the Summary view did not take the
     * key first ({@link #ALWAYS_ON}).
     */
    public static boolean isContextMenuKey(int keyCode, Set<Integer> enabledKeys) {
        if (!isValidContextKey(keyCode)) {
            return false;
        }

        return ALWAYS_ON.contains(keyCode) || enabledKeys != null && enabledKeys.contains(keyCode);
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
     * Whether a key is used once the card was asked to open its menu: the key is used only when the card handled it, so when
     * the OK long press is turned off the key goes on to the card's own key listener (which opens the menu of the always-on keys)
     *
     * @param opened the card handled the press (its long click listener returned true)
     */
    public static boolean isUsed(Result result, boolean opened) {
        return result == Result.CONSUME || result == Result.OPEN && opened;
    }

    /**
     * The toggled keys that are on, in the order of {@link #CHOICES}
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

    /**
     * The keys the user learned (not a choice nor always on), in key code order
     */
    public static List<Integer> learned(Set<Integer> enabledKeys) {
        List<Integer> keys = new ArrayList<>();

        if (enabledKeys != null) {
            for (int keyCode : new TreeSet<>(enabledKeys)) {
                if (!CHOICES.contains(keyCode) && !ALWAYS_ON.contains(keyCode) && isLearnableKey(keyCode)) {
                    keys.add(keyCode);
                }
            }
        }

        return keys;
    }
}
