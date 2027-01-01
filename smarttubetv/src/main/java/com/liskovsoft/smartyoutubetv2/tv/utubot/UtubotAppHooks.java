package com.liskovsoft.smartyoutubetv2.tv.utubot;

import android.app.Activity;
import android.app.Application;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;

import com.liskovsoft.smartyoutubetv2.common.diagnostics.AnrWatchdog;
import com.liskovsoft.smartyoutubetv2.common.diagnostics.ReportUploader;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotCutNotices;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotProgressConflictDialog;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotPlayerLog;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotScreen;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotScreenShare;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotScreenState;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotSettings;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotSettingsSyncRunner;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotUiHost;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotUpdates;
import com.liskovsoft.smartyoutubetv2.tv.ui.dialogs.AppDialogActivity;
import com.liskovsoft.smartyoutubetv2.tv.ui.playback.PlaybackActivity;

import java.util.Map;
import java.util.WeakHashMap;

/**
 * App-wide u-tubot hooks, installed with one call from MainApplication: the working badge (see UtubotBadgeController) on every screen
 * but the player, which keeps its picture clear, and which kind of screen is up, for the video menu (see UtubotUiHost).
 */
public final class UtubotAppHooks {
    private UtubotAppHooks() {
    }

    /**
     * The kind of screen an activity shows, as the screen state names it (ai/CONTRACT.md, "Screen state")
     */
    static String screenKindOf(Activity activity) {
        if (activity instanceof PlaybackActivity) {
            return UtubotScreenShare.isFilmPlaying() ? UtubotScreenState.FILM : UtubotScreenState.PLAYER;
        }

        String name = activity.getClass().getSimpleName();

        if (name.contains("Search")) {
            return UtubotScreenState.SEARCH;
        }

        if (name.contains("ChannelUploads") || name.contains("Channel")) {
            return UtubotScreenState.CHANNEL;
        }

        if (name.contains("Settings")) {
            return UtubotScreenState.SETTINGS;
        }

        if (name.contains("Browse")) {
            return UtubotScreenState.BROWSE;
        }

        return UtubotScreenState.OTHER;
    }

    /** One activity pauses before the next resumes: the app is away only if nothing has come to the front after this long */
    static final long AWAY_DELAY_MS = 1_000;
    private static final Handler sMain = new Handler(Looper.getMainLooper());
    private static final Runnable sAwayCheck = () -> {
        if (!UtubotScreen.isForeground()) {
            UtubotScreenShare.setAway();
        }
    };

    private static void scheduleAwayCheck() {
        sMain.removeCallbacks(sAwayCheck);
        sMain.postDelayed(sAwayCheck, AWAY_DELAY_MS);
    }

    public static void install(Application application) {
        if (!UtubotSettings.isBuiltIn()) {
            return;
        }

        UtubotScreenShare.reporter(application);

        UtubotProgressConflictDialog.wake();

        UtubotCutNotices.instance(application).install();
        UtubotDeviceCommandsRunner.start(application);
        // Crash reports and the player's event log, sent to the backend while nothing plays (see ReportUploader)
        UtubotPlayerLog.init(application);
        AnrWatchdog.start(application);
        ReportUploader.start(application);

        application.registerActivityLifecycleCallbacks(new Application.ActivityLifecycleCallbacks() {
            // The controller holds its activity weakly: a value that held its key would keep the entry from ever being collected
            private final Map<Activity, UtubotBadgeController> mControllers = new WeakHashMap<>();

            @Override
            public void onActivityResumed(Activity activity) {
                UtubotPlayerLog.setScreen(activity.getClass().getSimpleName());
                UtubotPlayerLog.event("activity.resumed", activity.getClass().getSimpleName());
                boolean isDialog = activity instanceof AppDialogActivity;
                UtubotScreen.onResumed(activity, isDialog);
                sMain.removeCallbacks(sAwayCheck);

                if (!isDialog) {
                    UtubotUiHost.setPlayerScreen(activity instanceof PlaybackActivity);
                    UtubotScreenShare.setScreen(screenKindOf(activity));

                    if (!(activity instanceof PlaybackActivity)) {
                        // The player closed or the app came back: an update that was found meanwhile is offered now
                        UtubotUpdates.onScreenAvailable();
                        // Started here and not only by the splash screen: the app opened as the TV's home screen has no splash, and a
                        // paired TV plays no film before its server has answered
                        UtubotSettingsSyncRunner.start(activity);
                        UtubotSettingsSyncRunner.requestNow(activity);
                        // The update schedule for the same reason: started only by the splash, it never ran on a TV opened as the
                        // home screen, so that TV never checked for an update (start is once, the later screens change nothing)
                        UtubotUpdates.start(activity);
                        UtubotProgressConflictDialog.showNext(activity);
                    }

                    // A cut or its failure that arrived while no screen was up is shown on this one
                    UtubotCutNotices.instance(activity).onScreenAvailable();
                } else if (UtubotScreenShare.isAway()) {
                    UtubotScreenShare.setScreen(UtubotScreenState.OTHER);
                }

                if (activity instanceof PlaybackActivity) {
                    return;
                }

                UtubotBadgeController controller = mControllers.get(activity);

                if (controller == null) {
                    controller = new UtubotBadgeController(activity);
                    mControllers.put(activity, controller);
                }

                controller.onResume();
            }

            @Override
            public void onActivityPaused(Activity activity) {
                UtubotPlayerLog.event("activity.paused", activity.getClass().getSimpleName());

                if (activity instanceof PlaybackActivity) {
                    UtubotPlayerLog.flushAsync();
                }

                UtubotScreen.onPaused(activity);

                scheduleAwayCheck();

                UtubotBadgeController controller = mControllers.get(activity);

                if (controller != null) {
                    controller.onPause();
                }
            }

            @Override
            public void onActivityDestroyed(Activity activity) {
                UtubotPlayerLog.event("activity.destroyed", activity.getClass().getSimpleName());

                if (activity instanceof PlaybackActivity) {
                    UtubotPlayerLog.flushAsync();
                    ReportUploader.onPlaybackEnded();
                }

                UtubotScreen.onPaused(activity);
                UtubotBadgeController controller = mControllers.remove(activity);

                if (controller != null) {
                    controller.onDestroy();
                }
            }

            @Override
            public void onActivityCreated(Activity activity, Bundle savedInstanceState) {
                UtubotPlayerLog.event("activity.created", activity.getClass().getSimpleName());
            }

            @Override
            public void onActivityStarted(Activity activity) {
            }

            @Override
            public void onActivityStopped(Activity activity) {
                UtubotPlayerLog.event("activity.stopped", activity.getClass().getSimpleName());

                if (activity instanceof PlaybackActivity) {
                    UtubotPlayerLog.flushAsync();
                }
            }

            @Override
            public void onActivitySaveInstanceState(Activity activity, Bundle outState) {
            }
        });
    }
}
