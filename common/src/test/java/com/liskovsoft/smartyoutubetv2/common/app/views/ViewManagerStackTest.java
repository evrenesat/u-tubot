package com.liskovsoft.smartyoutubetv2.common.app.views;

import android.app.Activity;
import android.app.Application;
import android.content.Intent;

import org.junit.After;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.Shadows;
import org.robolectric.annotation.Config;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;

/**
 * Finishing a screen that never resumed leaves the screen actually on top alone; a resumed screen returns to the screen under it.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class ViewManagerStackTest {
    private static final class BrowseView {
    }

    private static final class SettingsView {
    }

    private static final class BriefingView {
    }

    public static class BrowseActivity extends Activity {
    }

    public static class SettingsActivity extends Activity {
    }

    public static class BriefingActivity extends Activity {
    }

    private Application mApp;

    @After
    public void tearDown() {
        ViewManager.instance(RuntimeEnvironment.getApplication()).unregisterAll();
    }

    private ViewManager managerWithScreens() {
        mApp = RuntimeEnvironment.getApplication();
        ViewManager manager = ViewManager.instance(mApp);
        manager.register(BrowseView.class, BrowseActivity.class, null);
        manager.register(SettingsView.class, SettingsActivity.class, BrowseActivity.class);
        manager.register(BriefingView.class, BriefingActivity.class, BrowseActivity.class);
        manager.addTop(activity(BrowseActivity.class));
        manager.addTop(activity(SettingsActivity.class));
        while (Shadows.shadowOf(mApp).getNextStartedActivity() != null) {
        }
        return manager;
    }

    private static <T extends Activity> T activity(Class<T> activityClass) {
        Application app = RuntimeEnvironment.getApplication();
        T activity = Robolectric.buildActivity(activityClass).create().get();
        activity.setIntent(new Intent(app, activityClass));
        return activity;
    }

    @Test
    public void aBriefingThatNeverResumedLeavesSettingsOnTopAndStartsNothing() {
        ViewManager manager = managerWithScreens();
        assertEquals(SettingsView.class, manager.getTopView());

        BriefingActivity briefing = activity(BriefingActivity.class);
        manager.startParentView(briefing);

        assertEquals(SettingsView.class, manager.getTopView());
        assertNull(Shadows.shadowOf(mApp).getNextStartedActivity());
    }

    @Test
    public void aResumedBriefingReturnsToTheScreenThatOpenedIt() {
        ViewManager manager = managerWithScreens();
        BriefingActivity briefing = activity(BriefingActivity.class);
        manager.addTop(briefing);
        assertEquals(BriefingView.class, manager.getTopView());

        manager.startParentView(briefing);

        assertEquals(SettingsView.class, manager.getTopView());
        Intent started = Shadows.shadowOf(mApp).getNextStartedActivity();
        assertNotNull(started);
        assertEquals(SettingsActivity.class.getName(), started.getComponent().getClassName());
    }
}
