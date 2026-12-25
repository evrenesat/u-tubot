package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.annotation.SuppressLint;
import android.content.Context;
import android.content.SharedPreferences;

import androidx.annotation.Nullable;

import com.liskovsoft.sharedutils.helpers.AppInfoHelpers;
import com.liskovsoft.sharedutils.mylogger.Log;
import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.UiOptionItem;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.AppDialogPresenter;
import com.liskovsoft.smartyoutubetv2.common.utils.Utils;

import java.util.List;

import io.reactivex.Observable;
import io.reactivex.schedulers.Schedulers;

/**
 * "What's new in X", once after the app was updated: everything new since the version last seen (every version in between, not
 * only the installed one), fetched from the backend and shown as text under New, Fixed and Changed. A fresh install shows
 * nothing (it has no previous version to compare with), and neither does an update with nothing the owner can notice. The
 * installed version is recorded as seen only once the server's history has an entry for it: while it has none (the sync
 * lags the release), the notes are offered again at the next check instead of being lost.
 */
public final class UtubotWhatsNew {
    private static final String TAG = UtubotWhatsNew.class.getSimpleName();
    private static final String PREFS = "utubot_whats_new";
    private static final String KEY_SEEN_VERSION = "seen_version";
    /** Every version of a long jump is wanted; the backend caps the answer at 200 */
    private static final int MAX_VERSIONS = 200;
    private static boolean sIsLoading;

    private UtubotWhatsNew() {
    }

    /**
     * Whether the installed version is new to the user: it differs from the one the notes were last offered for
     *
     * @param seen empty on a fresh install
     */
    static boolean isPending(@Nullable String seen, @Nullable String installed) {
        return seen != null && !seen.isEmpty() && installed != null && !installed.isEmpty() && !seen.equals(installed);
    }

    /**
     * Whether the installed version may be recorded as seen: only once the server's history has an entry for it. While it
     * has none the update is offered again at the next check, so a sync that lags the release cannot lose its notes.
     */
    static boolean isRecordable(@Nullable List<UtubotChangelog.Entry> entries, @Nullable String installed) {
        return entries != null && installed != null && UtubotChangelog.find(entries, installed) != null;
    }

    /**
     * Offers the notes of an update that has not been offered yet, in the background. Call it where a dialog can be shown.
     *
     * @return true when an offer was started or is under way: the caller leaves the screen alone for now
     */
    @SuppressLint("CheckResult")
    public static synchronized boolean offerIfUpdated(Context context) {
        Context appContext = context.getApplicationContext();
        String installed = AppInfoHelpers.getAppVersionName(appContext);
        SharedPreferences prefs = appContext.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        String seen = prefs.getString(KEY_SEEN_VERSION, "");

        if (seen.isEmpty()) {
            prefs.edit().putString(KEY_SEEN_VERSION, installed).apply();
            return false;
        }

        if (!isPending(seen, installed)) {
            return false;
        }

        if (sIsLoading) {
            return true;
        }

        sIsLoading = true;
        UtubotRx.fromCallable(() -> UtubotChangelog.parse(UtubotManager.instance(appContext).newClient().changelogJson(UtubotChangelog.KIND_APP, MAX_VERSIONS)))
                .subscribeOn(Schedulers.io())
                .subscribe(entries -> Utils.post(() -> show(appContext, seen, installed, entries)), error -> {
                    // Not marked as seen: it is offered again at the next check
                    Log.e(TAG, "The notes of %s could not be loaded: %s", installed, error.getMessage());
                    sIsLoading = false;
                });

        return true;
    }

    private static void show(Context context, String seen, String installed, List<UtubotChangelog.Entry> entries) {
        sIsLoading = false;
        if (isRecordable(entries, installed)) {
            context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putString(KEY_SEEN_VERSION, installed).apply();
        }
        String text = UtubotChangelog.textSince(entries, seen, installed, context.getString(R.string.utubot_whats_new_since, seen));

        if (text == null) {
            return;
        }

        AppDialogPresenter dialog = AppDialogPresenter.instance(context);
        String title = context.getString(R.string.utubot_whats_new_in, installed);
        dialog.appendSingleButton(UiOptionItem.from(context.getString(R.string.utubot_whats_new_close), option -> dialog.closeDialog()));
        dialog.appendLongTextCategory(title, UiOptionItem.from(text), false);
        dialog.showDialog(title);
    }
}
