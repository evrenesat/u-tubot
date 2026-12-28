package com.liskovsoft.smartyoutubetv2.tv.utubot;

import android.app.Activity;
import android.app.Application;
import android.content.Context;
import android.view.View;
import android.view.ViewGroup;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotScreenState;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotSettings;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotSettingsSyncRunner;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotUpdates;

import org.junit.Assume;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.ConscryptMode;

import java.lang.reflect.Field;
import java.lang.reflect.Modifier;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotScreenShare;
import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertTrue;

/**
 * The app-wide hooks: the badge on every screen, and what the hooks keep of the screens they watch
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 33, application = Application.class)
@ConscryptMode(ConscryptMode.Mode.OFF)
public class UtubotAppHooksTest {
    private static int badgesIn(Activity activity) {
        ViewGroup content = activity.findViewById(android.R.id.content);
        int count = 0;

        for (int i = 0; i < content.getChildCount(); i++) {
            if (content.getChildAt(i) instanceof UtubotBadgeController.UtubotBadgeView) {
                count++;
            }
        }

        return count;
    }

    @Test
    public void everyScreenGetsOneBadgeAndLosesItWithTheScreen() {
        Assume.assumeTrue(UtubotSettings.isBuiltIn());
        UtubotAppHooks.install(RuntimeEnvironment.getApplication());

        org.robolectric.android.controller.ActivityController<UtubotPanelControllerTest.ScreenActivity> controller =
                Robolectric.buildActivity(UtubotPanelControllerTest.ScreenActivity.class).setup();
        Activity activity = controller.get();

        assertEquals(1, badgesIn(activity));

        controller.pause().resume();
        assertEquals("resuming again doesn't add a second badge", 1, badgesIn(activity));

        controller.pause().stop().destroy();
        assertEquals(0, badgesIn(activity));
    }

    /**
     * The app opened as the TV's home screen has no splash screen, and only the splash used to start the settings sync. A TV with a
     * fixed server key waits for its server's first answer about the Real-Debrid proxy before it plays films, so a screen that resumes
     * must start the sync itself (UTB-1228: the install failure of the happy-path step 2, releases 0.3.245 and 0.3.246).
     */
    @Test
    public void theFirstScreenStartsTheSettingsSyncWithoutASplash() throws Exception {
        Assume.assumeTrue(UtubotSettings.isBuiltIn());
        setStaticField(UtubotSettingsSyncRunner.class, "sInstance", null);

        UtubotAppHooks.install(RuntimeEnvironment.getApplication());
        org.robolectric.android.controller.ActivityController<UtubotPanelControllerTest.ScreenActivity> controller =
                Robolectric.buildActivity(UtubotPanelControllerTest.ScreenActivity.class).setup();

        try {
            assertNotNull("a screen without a splash must still start the settings sync",
                    getStaticField(UtubotSettingsSyncRunner.class, "sInstance"));
        } finally {
            controller.pause().stop().destroy();
            setStaticField(UtubotSettingsSyncRunner.class, "sInstance", null);
        }
    }

    /**
     * The update schedule had the same one-way start as the settings sync did: only the splash started it, so a TV opened as the
     * home screen never checked for an update. A screen that resumes must start it (UTB-2802).
     */
    @Test
    public void theFirstScreenStartsTheUpdateScheduleWithoutASplash() throws Exception {
        Assume.assumeTrue(UtubotSettings.isBuiltIn());
        setStaticField(UtubotUpdates.class, "sSchedule", null);

        UtubotAppHooks.install(RuntimeEnvironment.getApplication());
        org.robolectric.android.controller.ActivityController<UtubotPanelControllerTest.ScreenActivity> controller =
                Robolectric.buildActivity(UtubotPanelControllerTest.ScreenActivity.class).setup();

        try {
            assertNotNull("a screen without a splash must still start the update schedule",
                    getStaticField(UtubotUpdates.class, "sSchedule"));
        } finally {
            controller.pause().stop().destroy();
            setStaticField(UtubotUpdates.class, "sSchedule", null);
        }
    }

    @Test
    public void switchingScreensIsNotAwayButLeavingTheAppIsAfterTheDelay() {
        Assume.assumeTrue(UtubotSettings.isBuiltIn());
        UtubotAppHooks.install(RuntimeEnvironment.getApplication());
        UtubotScreenShare.setScreen(UtubotScreenState.PLAYER);
        UtubotScreenShare.setPlayback(new UtubotScreenState.Playback("abcdefghijk", "T", 5, 100, false, null), null);

        org.robolectric.android.controller.ActivityController<UtubotPanelControllerTest.ScreenActivity> controller =
                Robolectric.buildActivity(UtubotPanelControllerTest.ScreenActivity.class).setup();
        controller.pause();
        org.robolectric.shadows.ShadowLooper.idleMainLooper(UtubotAppHooks.AWAY_DELAY_MS / 2, java.util.concurrent.TimeUnit.MILLISECONDS);
        controller.resume();
        org.robolectric.shadows.ShadowLooper.idleMainLooper(UtubotAppHooks.AWAY_DELAY_MS * 3, java.util.concurrent.TimeUnit.MILLISECONDS);
        assertFalse("a quick switch is not away", UtubotScreenShare.isAway());

        controller.pause();
        org.robolectric.shadows.ShadowLooper.idleMainLooper(UtubotAppHooks.AWAY_DELAY_MS + 100, java.util.concurrent.TimeUnit.MILLISECONDS);
        assertTrue(UtubotScreenShare.isAway());
    }

    public static final class ChannelsLauncherActivity extends Activity {
    }

    public static final class SearchResultsActivity extends Activity {
    }

    public static final class BrowseSectionActivity extends Activity {
    }

    public static final class SettingsDialogActivity extends Activity {
    }

    public static final class OtherActivity extends Activity {
    }

    @Test
    public void screenKindOfNamesTheScreenByItsActivity() {
        assertEquals(UtubotScreenState.CHANNEL, UtubotAppHooks.screenKindOf(new ChannelsLauncherActivity()));
        assertEquals(UtubotScreenState.SEARCH, UtubotAppHooks.screenKindOf(new SearchResultsActivity()));
        assertEquals(UtubotScreenState.BROWSE, UtubotAppHooks.screenKindOf(new BrowseSectionActivity()));
        assertEquals(UtubotScreenState.SETTINGS, UtubotAppHooks.screenKindOf(new SettingsDialogActivity()));
        assertEquals(UtubotScreenState.OTHER, UtubotAppHooks.screenKindOf(new OtherActivity()));
    }

    /**
     * The controllers are the values of a WeakHashMap keyed by their activity: a value that holds its key keeps the entry alive for
     * good. The activity and its views (which hold it as their context) may only be held weakly.
     */
    @Test
    public void theBadgeControllerHoldsNeitherItsActivityNorItsViewsStrongly() throws Exception {
        Activity activity = Robolectric.buildActivity(UtubotPanelControllerTest.ScreenActivity.class).setup().get();
        UtubotBadgeController controller = new UtubotBadgeController(activity);
        controller.onResume();

        assertHoldsNoActivityStrongly(controller);
        assertEquals(1, badgesIn(activity));

        controller.onDestroy();
        assertEquals(0, badgesIn(activity));
    }

    @Test
    public void aControllerWhoseActivityIsGoneDoesNothing() throws Exception {
        Activity activity = Robolectric.buildActivity(UtubotPanelControllerTest.ScreenActivity.class).setup().get();
        UtubotBadgeController controller = new UtubotBadgeController(activity);
        java.lang.ref.WeakReference<?> gone = new java.lang.ref.WeakReference<>(null);
        setField(controller, "mActivity", gone);

        controller.onResume();
        controller.onPause();
        controller.onDestroy();

        assertEquals(0, badgesIn(activity));
    }

    private static void assertHoldsNoActivityStrongly(Object owner) throws Exception {
        for (Class<?> type = owner.getClass(); type != null && type != Object.class; type = type.getSuperclass()) {
            for (Field field : type.getDeclaredFields()) {
                if (Modifier.isStatic(field.getModifiers()) || field.getType().isPrimitive()) {
                    continue;
                }

                field.setAccessible(true);
                Object value = field.get(owner);
                String where = type.getSimpleName() + "." + field.getName();

                assertFalse(where + " holds an activity or a context", value instanceof Context);
                assertFalse(where + " holds a view, which holds the activity as its context", value instanceof View);

                // A lambda or listener kept here must not capture one either
                if (value != null && (value.getClass().isSynthetic() || value.getClass().isAnonymousClass())) {
                    for (Field captured : value.getClass().getDeclaredFields()) {
                        captured.setAccessible(true);
                        Object inner = captured.get(value);

                        assertFalse(where + " captures an activity or a context", inner instanceof Context);
                        assertFalse(where + " captures a view", inner instanceof View);
                    }
                }
            }
        }
    }

    private static void setField(Object owner, String name, Object value) throws Exception {
        Field field = owner.getClass().getDeclaredField(name);
        field.setAccessible(true);
        field.set(owner, value);
    }

    private static void setStaticField(Class<?> type, String name, Object value) throws Exception {
        Field field = type.getDeclaredField(name);
        field.setAccessible(true);
        field.set(null, value);
    }

    private static Object getStaticField(Class<?> type, String name) throws Exception {
        Field field = type.getDeclaredField(name);
        field.setAccessible(true);
        return field.get(null);
    }

    @Test
    public void theHelperSeesAStrongHold() throws Exception {
        class Holder {
            final Context mContext = RuntimeEnvironment.getApplication();
        }

        try {
            assertHoldsNoActivityStrongly(new Holder());
        } catch (AssertionError expected) {
            assertTrue(expected.getMessage().contains("holds an activity or a context"));
            return;
        }

        throw new AssertionError("a Context field went unnoticed");
    }
}
