package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;
import android.content.SharedPreferences;

/**
 * What the app channel last offered (version name and versionCode), so the Updates menu shows the same state as the notice. Whether it
 * counts as an update is decided each time against the installed versionCode, never stored: after an install the same record reads
 * "up to date".
 */
public final class UtubotUpdateState {
    private static final String PREFS = "utubot_update_state";
    private static final String KEY_NAME = "offered_name";
    private static final String KEY_CODE = "offered_code";

    private UtubotUpdateState() {
    }

    static void record(Context context, String versionName, int versionCode) {
        prefs(context).edit().putString(KEY_NAME, versionName != null ? versionName : "").putInt(KEY_CODE, versionCode).apply();
    }

    /** The version the channel offers and that is newer than the installed app; empty when the app is up to date or nothing was checked */
    public static String newerVersionName(Context context) {
        SharedPreferences prefs = prefs(context);

        return isNewer(prefs.getInt(KEY_CODE, 0), UtubotUpdateChecker.installedVersionCode(context)) ? prefs.getString(KEY_NAME, "") : "";
    }

    static boolean isNewer(int offeredCode, int installedCode) {
        return offeredCode > 0 && installedCode > 0 && offeredCode > installedCode;
    }

    private static SharedPreferences prefs(Context context) {
        return context.getApplicationContext().getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }
}
