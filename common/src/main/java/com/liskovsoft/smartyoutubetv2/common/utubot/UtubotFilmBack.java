package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.app.Activity;
import android.content.Context;
import android.content.Intent;

import androidx.annotation.Nullable;

/**
 * Back on the film details screen (UTB-1257). The screen is started in a task of its own (FLAG_ACTIVITY_NEW_TASK from a Films row, the one
 * search or the developer entry) and the screens of the app are singleInstance activities, so the system's Back would close that task and
 * end the app instead of returning to the list. The screen that opened it is kept in its intent and Back brings it to the front, the way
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
        if (context instanceof Activity) {
            intent.putExtra(EXTRA_PARENT, ((Activity) context).getClass().getName());
        }

        return intent;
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
}