package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.view.KeyEvent;

import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.UiOptionItem;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.AppDialogPresenter;

import java.util.ArrayList;
import java.util.List;

/**
 * Settings → u·tubot → Remote → Test remote keys: shows the last key events the app receives, so the owner can see which keys
 * reach it from any remote. While it is open it takes every key; BACK held for a second closes it.
 */
public final class UtubotRemoteTester {
    /** How long BACK is held before the tester closes */
    public static final long CLOSE_HOLD_MS = 1000;
    /** A key held past the long press time shows its mark: the text is shown again just after that */
    private static final long LONG_MARK_MS = RemoteKeyLog.LONG_PRESS_MS + 20;
    private static final Handler sHandler = new Handler(Looper.getMainLooper());
    private static Context sContext;
    private static RemoteKeyLog sLog;
    private static boolean sBackHeld;

    private static final Runnable sRefresh = () -> {
        if (sLog != null) {
            show();
        }
    };

    private static final Runnable sCloseOnHold = () -> {
        if (sBackHeld) {
            close();
        }
    };

    private UtubotRemoteTester() {
    }

    public static boolean isShown() {
        return sLog != null;
    }

    /**
     * Opens the tester: a text dialog that shows the key events as they come
     */
    public static void start(Context context) {
        if (sLog != null) {
            return;
        }

        sContext = context;
        sLog = new RemoteKeyLog();
        sBackHeld = false;
        show();
    }

    /**
     * Gets every key event before the dialog does while the tester is open. The key is logged and used; BACK held for
     * {@link #CLOSE_HOLD_MS} closes the tester.
     *
     * @return true when the tester is open and the key is used by it
     */
    public static boolean onKeyEvent(KeyEvent event) {
        if (sLog == null || event == null) {
            return false;
        }

        if (!AppDialogPresenter.instance(sContext).isDialogShown()) {
            stop();
            return false;
        }

        int keyCode = event.getKeyCode();
        int action = event.getAction();
        sLog.record(keyCode, KeyEvent.keyCodeToString(keyCode), action, event.getRepeatCount(), SystemClock.uptimeMillis());

        if (UtubotKeys.isBackKey(keyCode)) {
            if (action == KeyEvent.ACTION_DOWN && !sBackHeld) {
                sBackHeld = true;
                sHandler.postDelayed(sCloseOnHold, CLOSE_HOLD_MS);
            } else if (action == KeyEvent.ACTION_UP) {
                sBackHeld = false;
                sHandler.removeCallbacks(sCloseOnHold);
            }
        }

        if (action == KeyEvent.ACTION_DOWN) {
            sHandler.removeCallbacks(sRefresh);
            show();
            sHandler.postDelayed(sRefresh, LONG_MARK_MS);
        } else {
            show();
        }

        return true;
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

    private static void show() {
        if (sContext == null || sLog == null) {
            return;
        }

        AppDialogPresenter dialog = AppDialogPresenter.instance(sContext);
        dialog.enableReplace(true);
        dialog.appendLongTextCategory(sContext.getString(R.string.utubot_remote_test_hint), UiOptionItem.from(
                String.join("\n", lines(sLog, sContext, SystemClock.uptimeMillis()))), false);
        dialog.showDialog(sContext.getString(R.string.utubot_remote_test_title));
    }

    private static void close() {
        AppDialogPresenter.instance(sContext).closeDialog();
        stop();
    }

    private static void stop() {
        sHandler.removeCallbacks(sRefresh);
        sHandler.removeCallbacks(sCloseOnHold);
        sLog = null;
        sBackHeld = false;
        sContext = null;
    }
}
