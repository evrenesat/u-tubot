package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.annotation.SuppressLint;
import android.content.Context;
import android.content.SharedPreferences;

import androidx.annotation.Nullable;

import com.liskovsoft.sharedutils.helpers.AppInfoHelpers;
import com.liskovsoft.sharedutils.helpers.MessageHelpers;
import com.liskovsoft.sharedutils.mylogger.Log;
import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.UiOptionItem;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.AppDialogPresenter;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.ReleaseNotesPresenter;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.dialogs.AppUpdatePresenter;
import com.liskovsoft.smartyoutubetv2.common.misc.GitHubReleases;
import com.liskovsoft.smartyoutubetv2.common.utils.Utils;
import androidx.webkit.WebViewCompat;

import java.util.ArrayList;
import java.util.List;
import java.util.TimeZone;

import io.reactivex.Observable;
import io.reactivex.schedulers.Schedulers;

/**
 * "What's new in X", once after the app was updated: everything new since the version last seen (every version in between, not
 * only the installed one), fetched from the backend and shown as text under New, Fixed and Changed. A fresh install shows
 * nothing (it has no previous version to compare with), and neither does an update with nothing the owner can notice. The
 * installed version is recorded as seen once the server's history has an entry for it; while it has none (the sync lags the
 * release) the notes are offered again at the next check instead of being lost, at most {@link #MAX_OFFERS} times, so a
 * build the server never learns of cannot hold the automatic update check for good.
 */
public final class UtubotWhatsNew {
    private static final String TAG = UtubotWhatsNew.class.getSimpleName();
    private static final String PREFS = "utubot_whats_new";
    private static final String KEY_SEEN_VERSION = "seen_version";
    /** The version the offers are counted for, and how many were made while the server's history had no entry for it */
    private static final String KEY_OFFER_VERSION = "offer_version";
    private static final String KEY_OFFER_COUNT = "offer_count";
    /** How often the notes of one version are offered while the server's history has no entry for it: a sync that lags
     *  the release gets a few rounds to catch up, and then the offering ends and the update check runs again */
    static final int MAX_OFFERS = 3;
    /** Every version of a long jump is wanted; the backend caps the answer at 200 */
    public static final int MAX_VERSIONS = 200;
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
     * The offers already made for {@code installed}: the count stored for another version is none, so a further update
     * starts counting anew.
     */
    static int offersFor(@Nullable String offerVersion, int storedOffers, @Nullable String installed) {
        return installed != null && installed.equals(offerVersion) ? storedOffers : 0;
    }

    /**
     * Whether the installed version is recorded as seen after this answer: once the server's history has an entry for it,
     * or once its notes were offered {@link #MAX_OFFERS} times without one. While the sync merely lags the release the
     * update is offered again at the next check, so it cannot lose its notes; a build the server never learns of (a
     * sideloaded prerelease, a local debug APK) must not hold the automatic update check for good.
     *
     * @param offers how many times the notes were offered for this version, this answer included
     */
    static boolean isRecordable(@Nullable List<UtubotChangelog.Entry> entries, @Nullable String installed, int offers) {
        return offers >= MAX_OFFERS
                || (entries != null && installed != null && UtubotChangelog.find(entries, installed) != null);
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
        UtubotRx.fromCallable(() -> {
            UtubotClient client = UtubotManager.instance(appContext).newClient();
            List<List<UtubotChangelog.Entry>> both = new ArrayList<>();
            both.add(UtubotChangelog.parse(client.changelogJson(UtubotChangelog.KIND_APP, MAX_VERSIONS)));
            both.add(UtubotChangelog.parse(client.changelogJson(UtubotChangelog.KIND_BACKEND, MAX_VERSIONS)));
            return both;
        })
                .subscribeOn(Schedulers.io())
                .subscribe(both -> Utils.post(() -> show(appContext, seen, installed, both.get(0), both.get(1))), error -> {
                    // Not marked as seen: it is offered again at the next check
                    Log.e(TAG, "The notes of %s could not be loaded: %s", installed, error.getMessage());
                    sIsLoading = false;
                });

        return true;
    }

    private static void show(Context context, String seen, String installed,
                            List<UtubotChangelog.Entry> app, List<UtubotChangelog.Entry> backend) {
        sIsLoading = false;
        SharedPreferences prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        int offers = offersFor(prefs.getString(KEY_OFFER_VERSION, ""), prefs.getInt(KEY_OFFER_COUNT, 0), installed) + 1;
        SharedPreferences.Editor edit = prefs.edit().putString(KEY_OFFER_VERSION, installed).putInt(KEY_OFFER_COUNT, offers);
        if (isRecordable(app, installed, offers)) {
            edit.putString(KEY_SEEN_VERSION, installed);
        }
        edit.apply();
        String text = UtubotChangelog.textSince(app, seen, installed, context.getString(R.string.utubot_whats_new_since, seen));

        if (text == null) {
            return;
        }

        showPage(context, app, backend, null);
    }

    /**
     * One page with every app version and the server deploys; over the whole screen when a WebView is present,
     * else as one dialog with the text and the update button
     */
    public static void showPage(Context context, List<UtubotChangelog.Entry> app, List<UtubotChangelog.Entry> backend,
                                @Nullable Runnable onClose) {
        String installed = AppInfoHelpers.getAppVersionName(context);
        String newer = UtubotUpdateState.newerVersionName(context);
        UtubotWhatsNewPage page = UtubotWhatsNewPage.build(app, backend, installed, newer, TimeZone.getDefault(),
                new UtubotWhatsNewPage.Labels(
                        context.getString(R.string.utubot_whats_new_installed),
                        context.getString(R.string.utubot_whats_new_not_installed),
                        context.getString(R.string.utubot_whats_new_update),
                        context.getString(R.string.utubot_whats_new_server),
                        context.getString(R.string.utubot_whats_new_no_changes),
                        context.getString(R.string.utubot_whats_new_no_notes)));

        if (page.versions == 0) {
            MessageHelpers.showMessage(context, R.string.utubot_whats_new_none);
            return;
        }

        if (WebViewCompat.getCurrentWebViewPackage(context) != null) {
            ReleaseNotesPresenter.instance(context).show(pageRelease(context.getString(R.string.utubot_whats_new), page), onClose);
            return;
        }

        AppDialogPresenter dialog = AppDialogPresenter.instance(context);
        String title = context.getString(R.string.utubot_whats_new);
        if (!page.updateLabel.isEmpty()) {
            dialog.appendSingleButton(UiOptionItem.from(page.updateLabel,
                    option -> AppUpdatePresenter.instance(context).start(true)));
        }
        dialog.appendLongTextCategory(title, UiOptionItem.from(page.text), false);
        dialog.showDialog(title);
    }

    static GitHubReleases.Release pageRelease(String title, UtubotWhatsNewPage page) {
        return new GitHubReleases.Release(title, "", page.html, 0);
    }
}
