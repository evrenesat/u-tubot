package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.app.Activity;
import android.content.Context;
import android.content.ContextWrapper;
import android.content.Intent;

import androidx.annotation.Nullable;

import com.liskovsoft.smartyoutubetv2.common.app.views.ViewManager;

/**
 * Back on the film details screen (UTB-1257). The screen is started in a task of its own (FLAG_ACTIVITY_NEW_TASK from a Films row, the one
 * search or the developer entry) and the screens of the app are singleInstance activities, so the system's Back would end that task and
 * close the app instead of returning to the list. The screen that opened it is kept in its intent and Back brings it to the front, the way
 * the player's Back brings the details screen back (ViewManager#setFilmParent). The extra is part of the intent, so Back still knows where
 * to go after the screen was recreated.
 */
public final class UtubotFilmBack {
    /** The intent extra that names the screen which opened the details: its class name */
    public static final String EXTRA_PARENT = "utubot_parent";

    private UtubotFilmBack() {
    }

    /** The intent that opens the details, with the screen that opens it added when the caller is one of the app's screens */
    public static Intent withParent(Intent intent, @Nullable Context context) {
        Activity screen = screen(context);

        if (screen != null) {
            intent.putExtra(EXTRA_PARENT, screen.getClass().getName());
        }

        return intent;
    }

    /**
     * Back on the details screen: the screen that opened it comes to the front, and with no opener recorded (or an opener this build
     * cannot start) the app's own screen does. The details screen ends either way, so the app is never left without a screen of its own.
     */
    public static void back(Activity screen) {
        Intent back = backTo(screen, screen.getIntent());

        if (back == null || !broughtToFront(screen, back)) {
            ViewManager.instance(screen).startDefaultView();
        }

        screen.finish();
    }

    /** The opener comes to the front; false when it cannot be started (its class is not in this build: an extra of an older one) */
    private static boolean broughtToFront(Activity screen, Intent back) {
        try {
            screen.startActivity(back);

            return true;
        } catch (RuntimeException e) {
            UtubotFilmLog.failed("film details back", null, e);

            return false;
        }
    }

    /**
     * Where Back on the details screen goes: the screen that opened it, brought to the front (the instance that is there, nothing is
     * recreated). Null when nobody recorded an opener (a launcher, a debug harness): the caller then goes to the app's own screen.
     */
    @Nullable
    public static Intent backTo(@Nullable Context context, @Nullable Intent opened) {
        String parent = opened == null ? null : opened.getStringExtra(EXTRA_PARENT);

        if (context == null || parent == null || parent.isEmpty()) {
            return null;
        }

        Intent intent = new Intent().setClassName(context, parent);
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_REORDER_TO_FRONT);

        return intent;
    }

    /** The screen a context belongs to (the context of a view is a wrapper of it); null when there is none (a service, the app) */
    @Nullable
    private static Activity screen(@Nullable Context context) {
        Context current = context;

        while (current instanceof ContextWrapper && !(current instanceof Activity)) {
            current = ((ContextWrapper) current).getBaseContext();
        }

        return current instanceof Activity ? (Activity) current : null;
    }
}
