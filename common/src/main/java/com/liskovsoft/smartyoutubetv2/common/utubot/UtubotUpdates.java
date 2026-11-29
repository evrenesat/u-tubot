package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.annotation.SuppressLint;
import android.content.Context;

import com.liskovsoft.sharedutils.mylogger.Log;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.AppDialogPresenter;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.BrowsePresenter;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.dialogs.AppUpdatePresenter;
import com.liskovsoft.smartyoutubetv2.common.app.views.ViewManager;
import com.liskovsoft.smartyoutubetv2.common.utils.Utils;

/**
 * The automatic update check of the built-in flavor: it runs Electric Eel's update flow (AppUpdatePresenter: version check against
 * the stored update URL, download of the APK of the device's ABI, the update dialog with the changelog, the installer) after the
 * app starts and every interval set in the settings.
 */
public final class UtubotUpdates {
    private static final String TAG = UtubotUpdates.class.getSimpleName();
    @SuppressLint("StaticFieldLeak")
    private static UtubotUpdateSchedule sSchedule;

    private UtubotUpdates() {
    }

    /**
     * Starts the schedule, once. Nothing in the other flavors.
     */
    public static synchronized void start(Context context) {
        if (!UtubotSettings.isBuiltIn()) {
            return;
        }

        if (sSchedule == null) {
            Context appContext = context.getApplicationContext();
            sSchedule = new UtubotUpdateSchedule(UtubotScheduler.mainThread(), () -> check(appContext),
                    () -> UtubotSettings.instance(appContext).getUpdateIntervalMinutes() * UtubotUpdateSchedule.MS_PER_MINUTE,
                    () -> UtubotSettings.instance(appContext).isUpdateChecksEnabled());
        }

        sSchedule.start();
    }

    /**
     * Replaces the schedule (null: none), for tests
     */
    static synchronized void useSchedule(UtubotUpdateSchedule schedule) {
        sSchedule = schedule;
    }

    /**
     * An update was found and could not be shown (the player is open, the app is in the background): it is offered again soon,
     * not at the next scheduled check.
     */
    public static synchronized void onUpdateDeferred() {
        if (sSchedule != null) {
            Log.d(TAG, "An update is waiting for a screen to show it");
            sSchedule.onUpdateDeferred();
        }
    }

    /**
     * A screen that can show the update dialog is up (the player closed, the app came back to the front)
     */
    public static synchronized void onScreenAvailable() {
        if (sSchedule != null) {
            sSchedule.onScreenAvailable();
        }
    }

    /** The newest versionCode the server's channel last announced and this TV already acted on */
    private static int sAnnouncedCode;

    /**
     * Whether an announced channel version calls for a check now: it is newer than the installed app (by versionCode, as the checker
     * decides) and it is not the one this run already checked for. Equal or older never does.
     */
    static boolean shouldCheckFor(int announcedCode, int installedCode, int alreadyChecked) {
        return announcedCode > 0 && installedCode > 0 && announcedCode > installedCode && announcedCode != alreadyChecked;
    }

    /**
     * The settings long poll brings the newest versionCode of the app channel: a new release is looked at once, not at the next
     * scheduled check. No new loop: it rides on the sync that already runs while the app is in front.
     */
    public static synchronized void onChannelAnnounced(Context context, int announcedCode) {
        if (!UtubotSettings.isBuiltIn()) {
            return;
        }

        Context appContext = context.getApplicationContext();

        if (!UtubotSettings.instance(appContext).isUpdateChecksEnabled()
                || !shouldCheckFor(announcedCode, UtubotUpdateChecker.installedVersionCode(appContext), sAnnouncedCode)) {
            return;
        }

        if (check(appContext)) {
            sAnnouncedCode = announcedCode;
        } else if (sSchedule != null) {
            // The player or a dialog is up: offered again as soon as a screen is free
            sSchedule.onUpdateDeferred();
        }
    }

    private static boolean check(Context appContext) {
        if (UtubotSettings.instance(appContext).getUpdateUrl().isEmpty()) {
            return false;
        }

        ViewManager viewManager = ViewManager.instance(appContext);

        // The update dialog is shown only over the browse screens
        if (!Utils.isAppInForegroundFixed() || viewManager.isPlayerInForeground() || AppDialogPresenter.instance(appContext).isDialogShown()) {
            return false;
        }

        // After an update its notes come first, as text; the update check follows at the next round
        if (UtubotWhatsNew.offerIfUpdated(appContext)) {
            return true;
        }

        Log.d(TAG, "Checking for updates");
        AppUpdatePresenter.instance(BrowsePresenter.instance(appContext).getContext()).startAutomatic();

        return true;
    }
}
