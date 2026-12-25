package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.view.KeyEvent;
import android.view.ViewConfiguration;

import com.liskovsoft.sharedutils.helpers.MessageHelpers;
import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.OptionItem;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.UiOptionItem;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.AppDialogPresenter;

import java.util.ArrayList;
import java.util.List;
import java.util.Set;

/**
 * Settings → u·tubot → Remote → Test remote keys: shows the last key events the app receives, so the owner can see which keys
 * reach it from any remote. Its list is built once and the text of its rows is then set in place, so a key never rebuilds the
 * dialog: the D-pad and OK keep working and the focus stays where it is. UP, DOWN and OK go on to the dialog (so its button can
 * be pressed); every other key is used here, LEFT and RIGHT included, because the dialog closes on them. BACK pressed three
 * times within {@link #BACK_TRIPLE_MS} or held for {@link #CLOSE_HOLD_MS} closes it, and so does a stretch of
 * {@link #IDLE_CLOSE_MS} without a key; it then goes back into Settings → Remote, the list it was opened from.
 */
public final class UtubotRemoteTester {
    /** How long BACK is held before the tester closes */
    public static final long CLOSE_HOLD_MS = 1000;
    /** Three BACK presses within this time close the tester */
    public static final long BACK_TRIPLE_MS = 2000;
    public static final int BACK_TRIPLE_COUNT = 3;
    /** The tester closes after this long without a key */
    public static final long IDLE_CLOSE_MS = 15_000;
    /** The key lines are drawn again this long after the threshold, so the long press mark is seen while the key is held */
    private static final long LONG_MARK_SLACK_MS = 20;
    private static final Handler sHandler = new Handler(Looper.getMainLooper());
    private static Context sContext;
    private static RemoteKeyLog sLog;
    /** The row of the dialog that holds the keys, its text set in place as they come */
    private static OptionItem sLogItem;
    private static boolean sBackHeld;
    private static int sBackCount;
    private static long sFirstBackMs;
    private static int sLearnKeyCode = KeyEvent.KEYCODE_UNKNOWN;

    private static final Runnable sRefresh = UtubotRemoteTester::refresh;

    private static final Runnable sCloseOnHold = () -> {
        if (sBackHeld) {
            close();
        }
    };

    private static final Runnable sCloseOnIdle = UtubotRemoteTester::close;

    private UtubotRemoteTester() {
    }

    public static boolean isShown() {
        return sLog != null && isDialogOpen();
    }

    /**
     * Opens the tester: a text dialog that shows the key events as they come
     */
    public static void start(Context context) {
        if (sLog != null && !isDialogOpen()) {
            stop();
        }

        if (sLog != null) {
            return;
        }

        sContext = context;
        sLog = new RemoteKeyLog();
        sLog.setLongPressMs(ViewConfiguration.getLongPressTimeout());
        sBackHeld = false;
        resetBack();
        sLearnKeyCode = KeyEvent.KEYCODE_UNKNOWN;
        restartIdle();
        show();
    }

    /**
     * Gets every key event before the dialog does while the tester is open. UP, DOWN and OK go on to the dialog; the other keys
     * are logged and used here. No key rebuilds the dialog: the keys are set in place (see {@link #refresh()}).
     *
     * @return true when the tester is open and the key is used by it
     */
    public static boolean onKeyEvent(KeyEvent event) {
        if (sLog == null || event == null) {
            return false;
        }

        if (!isDialogOpen()) {
            stop();
            return false;
        }

        int keyCode = event.getKeyCode();
        int action = event.getAction();
        // The time of the event and the time the key went down: the held time is measured on the event clock, not on the dispatch
        sLog.record(keyCode, KeyEvent.keyCodeToString(keyCode), action, event.getRepeatCount(), event.getEventTime(),
                event.getDownTime());
        restartIdle();

        boolean passToDialog = isPassedToDialog(keyCode);

        if (action == KeyEvent.ACTION_DOWN && ContextKeys.isLearnableKey(keyCode)) {
            sLearnKeyCode = keyCode;
        }

        if (UtubotKeys.isBackKey(keyCode)) {
            onBack(event);
        }

        if (sLog == null) {
            return true;
        }

        if (action == KeyEvent.ACTION_DOWN) {
            sHandler.removeCallbacks(sRefresh);
            refresh();
            sHandler.postDelayed(sRefresh, sLog.getLongPressMs() + LONG_MARK_SLACK_MS);
        } else {
            refresh();
        }

        return !passToDialog;
    }

    /**
     * The keys the dialog takes: UP, DOWN and OK, so its button can be pressed. LEFT and RIGHT are not: the dialog closes on
     * them (AppDialogActivity), so the tester uses them and logs them.
     */
    static boolean isPassedToDialog(int keyCode) {
        return keyCode == KeyEvent.KEYCODE_DPAD_UP || keyCode == KeyEvent.KEYCODE_DPAD_DOWN
                || keyCode == KeyEvent.KEYCODE_DPAD_CENTER || keyCode == KeyEvent.KEYCODE_ENTER;
    }

    private static void onBack(KeyEvent event) {
        int action = event.getAction();

        if (action == KeyEvent.ACTION_DOWN && event.getRepeatCount() == 0) {
            long now = SystemClock.uptimeMillis();

            if (sBackCount == 0 || now - sFirstBackMs > BACK_TRIPLE_MS) {
                sBackCount = 0;
                sFirstBackMs = now;
            }

            sBackCount++;

            if (sBackCount >= BACK_TRIPLE_COUNT) {
                close();
                return;
            }
        }

        if (action == KeyEvent.ACTION_DOWN && !sBackHeld) {
            sBackHeld = true;
            sHandler.postDelayed(sCloseOnHold, CLOSE_HOLD_MS);
        } else if (action == KeyEvent.ACTION_UP) {
            sBackHeld = false;
            sHandler.removeCallbacks(sCloseOnHold);
        }
    }

    /**
     * The key the owner pressed last, for the button that makes it the menu key: only a learnable key counts
     */
    public static int learnKeyCode() {
        return sLearnKeyCode;
    }

    /**
     * The lines the tester shows: the last events, newest first, or a hint while none came yet
     */
    public static List<String> lines(RemoteKeyLog log, Context context, long nowMs) {
        List<String> lines = new ArrayList<>();

        if (log == null || log.isEmpty()) {
            lines.add(context.getString(R.string.utubot_remote_test_waiting));
            return lines;
        }

        for (RemoteKeyLog.Entry entry : log.entries()) {
            lines.add(RemoteKeyLog.format(entry, nowMs));
        }

        return lines;
    }

    private static boolean isDialogOpen() {
        return sContext != null && AppDialogPresenter.instance(sContext).isDialogShown();
    }

    /**
     * The dialog is built once, over the list it was opened from: closing it goes back into that list (Settings → Remote)
     */
    private static void show() {
        if (sContext == null || sLog == null) {
            return;
        }

        sLogItem = UiOptionItem.from(logText());
        AppDialogPresenter dialog = AppDialogPresenter.instance(sContext);
        dialog.appendLongTextCategory(sContext.getString(R.string.utubot_remote_test_hint), sLogItem, false);
        dialog.appendSingleButton(UiOptionItem.from(sContext.getString(R.string.utubot_remote_learn), option -> learnKey()));
        dialog.showDialog(sContext.getString(R.string.utubot_remote_test_title));
    }

    /**
     * The keys as they come, set in place: the dialog is not rebuilt, so its rows and its focus stay (a rebuild on every key
     * would put the focus back on the first row and "Use this key for the menu" could never be pressed)
     */
    private static void refresh() {
        if (sContext == null || sLog == null || sLogItem == null || !isDialogOpen()) {
            return;
        }

        AppDialogPresenter.instance(sContext).updateLongText(sLogItem, logText());
    }

    private static String logText() {
        return String.join("\n", lines(sLog, sContext, SystemClock.uptimeMillis()));
    }

    private static void learnKey() {
        Context context = sContext;

        if (context == null) {
            return;
        }

        if (learn(context, sLearnKeyCode)) {
            // After the press that clicked the button: the tester goes with the list it is replaced by
            sHandler.post(() -> {
                stop();
                UtubotSettingsPresenter.instance(context).showRemote(true);
            });
        }
    }

    /**
     * Makes the last learnable key pressed a context menu key: it is announced, and Settings → Remote takes the place of the
     * tester and lists it (with Remove). A key the app or the TV needs for itself is refused with a message and stored nowhere.
     *
     * @return true when the key was stored as a menu key
     */
    static boolean learn(Context context, int keyCode) {
        if (context == null) {
            return false;
        }

        if (!ContextKeys.isLearnableKey(keyCode)) {
            MessageHelpers.showMessage(context, R.string.utubot_remote_key_invalid);
            return false;
        }

        UtubotSettings settings = UtubotSettings.instance(context);
        Set<Integer> keys = settings.getContextMenuKeys();
        keys.add(keyCode);
        settings.setContextMenuKeys(keys);
        MessageHelpers.showMessage(context, R.string.utubot_remote_learned_done,
                UtubotSettingsPresenter.contextKeyName(context, keyCode));
        return true;
    }

    private static void restartIdle() {
        sHandler.removeCallbacks(sCloseOnIdle);
        sHandler.postDelayed(sCloseOnIdle, IDLE_CLOSE_MS);
    }

    private static void resetBack() {
        sBackCount = 0;
        sFirstBackMs = 0;
    }

    /**
     * Closes back into Settings → Remote, the list the tester was opened from, and not out of Settings
     */
    private static void close() {
        if (sContext != null) {
            AppDialogPresenter.instance(sContext).goBack();
        }
        stop();
    }

    private static void stop() {
        sHandler.removeCallbacks(sRefresh);
        sHandler.removeCallbacks(sCloseOnHold);
        sHandler.removeCallbacks(sCloseOnIdle);
        sLog = null;
        sLogItem = null;
        sBackHeld = false;
        resetBack();
        sLearnKeyCode = KeyEvent.KEYCODE_UNKNOWN;
        sContext = null;
    }
}
