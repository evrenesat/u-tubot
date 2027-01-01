package com.liskovsoft.smartyoutubetv2.common.app.views;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import android.annotation.SuppressLint;
import android.app.Activity;
import android.app.Fragment;
import android.content.ActivityNotFoundException;
import android.content.Context;
import android.content.Intent;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.lifecycle.Lifecycle;

import com.liskovsoft.sharedutils.helpers.FileHelpers;
import com.liskovsoft.sharedutils.helpers.Helpers;
import com.liskovsoft.sharedutils.helpers.MessageHelpers;
import com.liskovsoft.sharedutils.locale.LocaleUpdater;
import com.liskovsoft.sharedutils.misc.WeakHashSet;
import com.liskovsoft.sharedutils.mylogger.Log;
import com.liskovsoft.sharedutils.rx.RxHelper;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.AppDialogPresenter;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.BrowsePresenter;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.ChannelPresenter;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.ChannelUploadsPresenter;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.PlaybackPresenter;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.SearchPresenter;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.SplashPresenter;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.base.BasePresenter;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.dialogs.AppUpdatePresenter;
import com.liskovsoft.smartyoutubetv2.common.misc.MotherActivity;
import com.liskovsoft.smartyoutubetv2.common.utils.Utils;
import com.liskovsoft.youtubeapi.service.YouTubeServiceManager;

import java.util.HashMap;
import java.util.HashSet;
import java.util.Map;
import java.util.Set;
import java.util.Stack;

public class ViewManager {
    /**
     * Marks the intent of an activity coming back in an old theme (see skipStaleSnapshot)
     */
    private static final String EXTRA_THEME_CHANGED = "theme_changed";
    private static final String TAG = ViewManager.class.getSimpleName();
    @SuppressLint("StaticFieldLeak")
    private static ViewManager sInstance;
    private final Context mContext;
    private final Map<Class<?>, Class<? extends Activity>> mViewMapping;
    private final Map<Class<? extends Activity>, Class<? extends Activity>> mParentMapping;
    private final Stack<Class<? extends Activity>> mActivityStack;
    private Class<? extends Activity> mRootActivity;
    private Class<? extends Activity> mDefaultTop;
    private long mPrevThrottleTimeMS;
    private boolean mIsMoveToBackEnabled;
    private Class<? extends Activity> mFilmParent;
    private boolean mIsFinished;
    private boolean mIsPlayerOnlyModeEnabled;
    private long mPendingActivityMs;
    private Class<?> mPendingActivityClass;
    private WeakHashSet<Runnable> mOnFinish;
    /**
     * After the app is finished, unless it's started again before: its views hold these presenters then, a new instance
     * wouldn't reach them (e.g. the sidebar not updated by Set-up sections). On the main thread, where the views take them.
     */
    private final Runnable mResetPresenters = () -> {
        SplashPresenter.unhold();
        BrowsePresenter.unhold();
        AppUpdatePresenter.unhold();
        MotherActivity.invalidate();
    };

    private ViewManager(Context context) {
        mContext = context;
        mViewMapping = new HashMap<>();
        mParentMapping = new HashMap<>();
        mActivityStack = new Stack<>();
    }

    public static ViewManager instance(Context context) {
        if (sInstance == null) {
            sInstance = new ViewManager(context.getApplicationContext());
        }

        return sInstance;
    }

    public void register(Class<?> viewClass, Class<? extends Activity> activityClass) {
        register(viewClass, activityClass, null);
    }

    public void register(Class<?> viewClass, Class<? extends Activity> activityClass, Class<? extends Activity> parentActivityClass) {
        mViewMapping.put(viewClass, activityClass);

        if (parentActivityClass != null) {
            mParentMapping.put(activityClass, parentActivityClass);
        }
    }

    public void unregister(Class<?> viewClass) {
        mViewMapping.remove(viewClass);
    }

    /**
     * Before the activities of another skin are registered (see Skins): a parent of the old ones would match the new ones too
     * when they extend them
     */
    public void unregisterAll() {
        mViewMapping.clear();
        mParentMapping.clear();
    }

    /**
     * The activities of another skin show the same views (see Skins): the ones to go back to are the new ones
     *
     * @param replacements the new activity of each old one
     */
    public void replaceActivities(Map<Class<? extends Activity>, Class<? extends Activity>> replacements) {
        for (int i = 0; i < mActivityStack.size(); i++) {
            Class<? extends Activity> replacement = replacements.get(mActivityStack.get(i));

            if (replacement != null) {
                mActivityStack.set(i, replacement);
            }
        }

        // The new one may be in the stack already
        Set<Class<? extends Activity>> added = new HashSet<>();
        for (int i = mActivityStack.size() - 1; i >= 0; i--) {
            if (!added.add(mActivityStack.get(i))) {
                mActivityStack.remove(i);
            }
        }

        if (mDefaultTop != null && replacements.containsKey(mDefaultTop)) {
            mDefaultTop = replacements.get(mDefaultTop);
        }
    }

    public Class<? extends Activity> getActivity(Class<?> viewClass) {
        return mViewMapping.get(viewClass);
    }
    
    public Class<?> getView(Class<? extends Activity> activityClass) {
        return Helpers.getKey(mViewMapping, activityClass);
    }

    public Class<? extends Activity> getRootActivity() {
        return mRootActivity;
    }

    /**
     * Use carefully<br/>
     * On running activity, this method invokes standard activity lifecycle: pause, resume etc...
     */
    public void startView(Class<?> viewClass) {
        startView(viewClass, false);
    }

    /**
     * Use carefully<br/>
     * On running activity, this method invokes standard activity lifecycle: pause, resume etc...
     */
    public void startView(Class<?> viewClass, boolean forceStart) {
        // Skip starting activity twice to get rid of pausing/resuming activity cycle
        if (Utils.isAppInForegroundFixed() && getTopView() == viewClass) {
            Log.d(TAG, "View " + viewClass.getSimpleName() + " is on top already. Skipping start...");
            return;
        }

        mIsMoveToBackEnabled = false; // Essential part or new view will be pause immediately

        //if (!forceStart && doThrottle()) {
        //    Log.d(TAG, "Too many events. Skipping startView...");
        //    return;
        //}

        Class<?> activityClass = mViewMapping.get(viewClass);

        if (activityClass != null) {
            startActivity(activityClass);
        } else {
            Log.e(TAG, "Activity not registered for view " + viewClass.getSimpleName());
        }
    }

    public void startParentView(Activity activity) {
        Class<? extends Activity> topActivity = getTopActivity();

        if (topActivity == null || !topActivity.isInstance(activity)) {
            // The activity never resumed (so it is not on the stack yet) or another screen is above it: finishing it leaves
            // the screen that is actually on top as it is instead of popping it and launching its parent.
            return;
        }

        if (isFilmPlayer(activity)) {
            // The films screen that opened the player is under it: finishing the player shows it. The player still leaves the stack, or
            // startView takes it for the screen on top and never opens the next film (#300).
            removeTopActivity();
            returnToFilmScreen(activity);
            return;
        }

        if (activity.getIntent() != null) {
            removeTopActivity();

            Class<?> parentActivity = getTopActivity();

            if (parentActivity == null && !isPlayerOnlyModeEnabled()) {
                parentActivity = getDefaultParent(activity);
            }

            if (parentActivity == null || isPlayerOnlyModeEnabled()) {
                Log.d(TAG, "Parent activity name doesn't stored in registry. Exiting to Home...");

                mIsMoveToBackEnabled = true;

                if (isPlayerOnlyModeEnabled()) {
                    safeMoveTaskToBack(activity);
                }
            } else {
                try {
                    Log.d(TAG, "Launching parent activity: " + parentActivity.getSimpleName());
                    Intent intent = new Intent(activity, parentActivity);
                    skipStaleSnapshot(intent, parentActivity);

                    safeStartActivity(activity, intent);
                } catch (ActivityNotFoundException e) {
                    e.printStackTrace();
                    Log.e(TAG, "Parent activity not found.");
                }
            }
        }
    }

    /**
     * The films screen that started a film (its details screen) is the one Back returns to. It is not in the stack of screens, so a
     * Back that leaves it to the system can end on the TV's home screen when the player runs in a task of its own: the screen is
     * brought to the front explicitly (the instance that is there, nothing is recreated).
     */
    public void setFilmParent(@Nullable Class<? extends Activity> parent) {
        mFilmParent = parent;
    }

    private void returnToFilmScreen(Activity player) {
        mIsMoveToBackEnabled = false; // the app is not leaving

        if (mFilmParent == null) {
            return;
        }

        Intent intent = new Intent(player, mFilmParent);
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_REORDER_TO_FRONT);
        Log.d(TAG, "Film player finished. Returning to " + mFilmParent.getSimpleName());
        safeStartActivity(player, intent);
    }

    private boolean isFilmPlayer(Activity activity) {
        Video video = PlaybackPresenter.instance(mContext).getVideo();

        return video != null && video.isFilm() && activity.getClass() == mViewMapping.get(PlaybackView.class);
    }

    public boolean hasParentView(Activity activity) {
        return mActivityStack.size() > 1 || getDefaultParent(activity) != null;
    }

    public void startDefaultView() {
        mIsMoveToBackEnabled = false;
        mIsPlayerOnlyModeEnabled = false;

        Class<?> lastActivity;

        // Check that PIP window isn't closed by the user
        if (mDefaultTop != null && PlaybackPresenter.instance(mContext).isRunningInBackground()) {
            lastActivity = mDefaultTop;
        } else if (!mActivityStack.isEmpty()) {
            lastActivity = mActivityStack.peek();
        } else {
            lastActivity = mRootActivity;
        }

        Log.d(TAG, "Launching default activity: " + lastActivity.getSimpleName());

        startActivity(lastActivity);
    }

    private void startActivity(Class<?> activityClass) {
        Log.d(TAG, "Launching activity: " + activityClass.getSimpleName());

        mPendingActivityMs = System.currentTimeMillis();
        mPendingActivityClass = activityClass;

        Intent intent = new Intent(mContext, activityClass);

        // Fix: Calling startActivity() from outside of an Activity  context requires the FLAG_ACTIVITY_NEW_TASK flag
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        skipStaleSnapshot(intent, activityClass);

        safeStartActivity(mContext, intent);
    }

    /**
     * An activity coming back in an old skin or color scheme (picked since it was hidden): Android 11 shows the screenshot of
     * its task while it comes back (taken in the old colors, e.g. Hybrid's blue for half a second before Modern's grey on the
     * Shield). An intent with extras makes it skip that screenshot (ActivityRecord#allowTaskSnapshot): the screen before
     * stays until the activity draws, in the new colors (see MotherActivity#recreateIfThemeOrLocaleChanged).
     */
    private static void skipStaleSnapshot(Intent intent, Class<?> activityClass) {
        if (MotherActivity.hasStaleInstance(activityClass)) {
            intent.putExtra(EXTRA_THEME_CHANGED, true);
        }
    }

    private boolean doThrottle() {
        long currentTimeMS = System.currentTimeMillis();
        boolean skipEvent = currentTimeMS - mPrevThrottleTimeMS < 1_000;

        mPrevThrottleTimeMS = currentTimeMS;

        return skipEvent;
    }

    public void addTop(Activity activity) {
        if (checkMoveViewsToBack(activity)) {
            // NOTE: Unknown purpose of commented code!

            // Maybe finish whole app?
            // Move task to back is active.
            // So finishing the activity only.
            //((MotherActivity) activity).finishReally();
            return;
        }

        Class<? extends Activity> activityClass = activity.getClass();

        // Open from phone's history fix. Not parent? Make the root then.
        if (mParentMapping.get(activityClass) == null) {
            mActivityStack.clear();
        }

        // reorder activity
        mActivityStack.remove(activityClass);
        mActivityStack.push(activityClass);
    }

    private void removeTopActivity() {
        if (!mActivityStack.isEmpty()) {
            mActivityStack.pop();
        }
    }

    private Class<? extends Activity> getTopActivity() {
        Class<? extends Activity> result = null;

        if (!mActivityStack.isEmpty()) {
            result = mActivityStack.peek();
        }

        return result;
    }

    public void setRoot(@NonNull Class<? extends Activity> rootActivity) {
        mRootActivity = rootActivity;
    }

    private Class<?> getDefaultParent(Activity activity) {
        Class<?> parentActivity = null;

        for (Class<?> activityClass : mParentMapping.keySet()) {
            if (activityClass.isInstance(activity)) {
                parentActivity = mParentMapping.get(activityClass);
            }
        }

        return parentActivity;
    }

    public void blockTop(Activity activity) {
        mDefaultTop = activity == null ? null : activity.getClass();
    }

    public Class<? extends Activity> getBlockedTop() {
        return mDefaultTop;
    }

    public void removeTop(Activity activity) {
        mActivityStack.remove(activity.getClass());
    }

    private boolean checkMoveViewsToBack(Activity activity) {
        if (mIsMoveToBackEnabled) {
            safeMoveTaskToBack(activity);

            return true;
        }

        return false;
    }

    public void enablePlayerOnlyMode(boolean enable) {
        // Ensure that we're not opening tube link from description dialog
        if (enable && AppDialogPresenter.instance(mContext).isDialogShown()) {
            return;
        }

        mIsPlayerOnlyModeEnabled = enable;
    }

    public boolean isPlayerOnlyModeEnabled() {
        //return mIsPlayerOnlyModeEnabled && PlaybackPresenter.instance(mContext).getBackgroundMode() != PlayerEngine.BACKGROUND_MODE_PIP;
        return mIsPlayerOnlyModeEnabled && !PlaybackPresenter.instance(mContext).isInPipMode();
    }

    public void clearCaches() {
        YouTubeServiceManager.instance().invalidateCache();
        // Note, also deletes cached flags (internal cache)
        // Note, deletes cached apks (external cache)
        FileHelpers.deleteCache(mContext);
        LocaleUpdater.clearCache();
    }

    /**
     * Finishes the app without killing it (by moves tasks to back).<br/>
     * The app continue to run in the background.
     * @param activity this activity
     */
    public void properlyFinishTheApp(Context activity) {
        if (activity instanceof MotherActivity) {
            Log.d(TAG, "Trying finish the app...");
            mIsMoveToBackEnabled = true; // close all activities below current one
            mIsFinished = true;

            mActivityStack.clear();

            ((MotherActivity) activity).finishReally();

            PlaybackPresenter.instance(activity).forceFinish();

            // NOTE: The device may hung (SecurityException: requires android.permission.BIND_ACCESSIBILITY_SERVICE)
            //exitToHomeScreen(); // fix open another app from the history stack

            // Fix: can't start finished app activity from history.
            // Do reset state because the app should continue to run in the background.
            // NOTE: Don't rely on MotherActivity.onDestroy() because activity can be killed silently.
            Utils.postDelayed(mResetPresenters, 1_000);
            RxHelper.runAsync(() -> {
                clearCaches();
                runOnFinish();
                mIsMoveToBackEnabled = false;
            }, 1_000);
        }
    }

    /**
     * SecurityException: requires android.permission.BIND_ACCESSIBILITY_SERVICE
     */
    private void exitToHomeScreen() {
        Intent intent = new Intent(Intent.ACTION_MAIN);
        intent.addCategory(Intent.CATEGORY_HOME);
        intent.setFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        safeStartActivity(mContext, intent);
    }

    public Class<?> getTopView() {
        Class<? extends Activity> topActivity = getTopActivity();

        if (topActivity == null) {
            return null;
        }

        for (Map.Entry<Class<?>, Class<? extends Activity>> entry: mViewMapping.entrySet()) {
            if (entry.getValue() == topActivity) {
                return entry.getKey();
            }
        }

        return null;
    }

    /**
     * Fix: java.lang.NullPointerException Attempt to read from field<br/>
     * 'com.android.server.am.TaskRecord com.android.server.am.ActivityRecord.task'<br/>
     * on a null object reference<br/>
     * <br/>
     * Fix: java.lang.IllegalArgumentException<br/>
     * View=android.widget.TextView not attached to window manager
     */
    private void safeMoveTaskToBack(Activity activity) {
        try {
            activity.moveTaskToBack(true);
        } catch (NullPointerException | IllegalArgumentException | IllegalStateException e) {
            // Pinned stack isn't top stack (IllegalStateException)
            Log.e(TAG, "Error when moving task to back: %s", e.getMessage());
        }
    }

    /**
     * Small delay to fix PIP transition bug (UI become unresponsive)
     */
    private void safeStartActivity(Context context, Intent intent) {
        mIsFinished = false;
        Utils.removeCallbacks(mResetPresenters);

        if (PlaybackPresenter.instance(mContext).isEngineBlocked()) { // Android 14 no-pip fix???
            Utils.postDelayed(() -> safeStartActivityInt(context, intent), 0); // 50 ms old val
        } else {
            safeStartActivityInt(context, intent);
        }
    }

    /**
     * Fix: java.lang.IllegalArgumentException<br/>
     * View=android.widget.TextView not attached to window manager
     */
    private void safeStartActivityInt(Context context, Intent intent) {
        try {
            context.startActivity(intent);
        } catch (IllegalArgumentException | ActivityNotFoundException | IndexOutOfBoundsException | NullPointerException | SecurityException e) {
            // NPE: Attempt to write to field 'boolean com.android.server.am.ActivityStack.mConfigWillChange' on a null object reference
            Log.e(TAG, "Error when starting activity: %s", e.getMessage());
            MessageHelpers.showLongMessage(context, e.getLocalizedMessage());
        }
    }

    public boolean isFinished() {
        return mIsFinished;
    }

    //public void enableMoveToBack(boolean enable) {
    //    mIsMoveToBackEnabled = enable;
    //}

    public boolean isNewViewPending() {
        return System.currentTimeMillis() - mPendingActivityMs < 1_000;
    }

    public boolean isViewPending(Class<?> viewClass) {
        return isNewViewPending() && mViewMapping.get(viewClass) == mPendingActivityClass;
    }

    public void refreshCurrentView() {
        Class<?> topView = getTopView();
        if (topView == BrowseView.class) {
            BrowsePresenter.instance(mContext).refresh();
        } else if (topView == ChannelUploadsView.class) {
            ChannelUploadsPresenter.instance(mContext).refresh();
        }
    }

    public boolean isVisible(Object view) {
        if (view instanceof Fragment) {
            return ((Fragment) view).isVisible();
        }

        if (view instanceof androidx.fragment.app.Fragment) {
            // Proper way to check the visibility
            return ((androidx.fragment.app.Fragment) view).getLifecycle().getCurrentState().isAtLeast(Lifecycle.State.STARTED);
        }

        return false;
    }

    public boolean isTopViewVisible() {
        BasePresenter<?> presenter = getTopPresenter();

        return presenter != null && isVisible(presenter.getView());
    }

    public static MotherActivity getMotherActivity(Object view) {
        MotherActivity motherActivity = null;

        if (view instanceof Fragment && ((Fragment) view).getActivity() instanceof MotherActivity) {
            motherActivity = ((MotherActivity) ((Fragment) view).getActivity());
        }

        if (view instanceof androidx.fragment.app.Fragment && ((androidx.fragment.app.Fragment) view).getActivity() instanceof MotherActivity) {
            motherActivity = ((MotherActivity) ((androidx.fragment.app.Fragment) view).getActivity());
        }

        return motherActivity;
    }

    public boolean isPlayerInForeground() {
        return Utils.isAppInForegroundFixed() && getTopView() == PlaybackView.class;
    }

    public void moveAppToForeground() {
        if (!Utils.isAppInForegroundFixed()) {
            startView(SplashView.class);
        }
    }

    public void movePlayerToForeground() {
        Utils.turnScreenOn(mContext);

        if (!isPlayerInForeground()) {
            startView(PlaybackView.class);
        }
    }

    public BasePresenter<?> getTopPresenter() {
        Class<?> topView = getTopView();

        if (topView == BrowseView.class) {
            return BrowsePresenter.instance(mContext);
        } else if (topView == SearchView.class) {
            return SearchPresenter.instance(mContext);
        } else if (topView == ChannelView.class) {
            return ChannelPresenter.instance(mContext);
        } else if (topView == ChannelUploadsView.class) {
            return ChannelUploadsPresenter.instance(mContext);
        } else if (topView == PlaybackView.class) {
            return PlaybackPresenter.instance(mContext);
        }

        return null;
    }

    /**
     * The app is started again (see SplashPresenter): it keeps its presenters too
     */
    public void cancelOnFinish() {
        Utils.removeCallbacks(mResetPresenters);

        if (mOnFinish != null) {
            mOnFinish.clear();
        }
    }

    public void addOnFinish(Runnable onFinish) {
        if (mOnFinish == null) {
            mOnFinish = new WeakHashSet<>();
        }

        mOnFinish.add(onFinish);
    }

    private void runOnFinish() {
        if (mOnFinish == null) {
            return;
        }

        mOnFinish.forEach(Runnable::run);
    }
}
