package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.app.Activity;
import android.app.Application;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.view.ContextThemeWrapper;

import com.liskovsoft.smartyoutubetv2.common.app.views.ViewManager;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.Shadows;
import org.robolectric.annotation.Config;
import org.robolectric.util.ReflectionHelpers;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

/**
 * Back on the film details screen (UTB-1257): the screen runs in a task of its own, so Back must bring the screen that opened it to the
 * front instead of closing the app. The opener is kept in the intent of every way in (a Films row, the one search, the developer entry).
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotFilmBackTest {
    /** One of the app's screens that opens the details (a browse or a search screen) */
    public static class Screen extends Activity {
    }

    /** The details screen itself: an empty one, the back of it is what is under test */
    public static class Details extends Activity {
    }

    /** The details screen whose opener cannot be started (its class is not in this build) */
    public static class StaleOpenerDetails extends Activity {
        @Override
        public void startActivity(Intent intent) {
            throw new ActivityNotFoundException("no such screen");
        }
    }

    private static Intent openedFrom(Screen screen) {
        UtubotFilmsBrowse.open(screen, UtubotFilmsBrowse.card("movie", "tt1", "One", "", "Film", 0f));

        return started();
    }

    /**
     * The ViewManager is a singleton of the process, made with the context of the test that reached it first: a fresh one, so the screen
     * Back starts is the one this test watches.
     */
    private static ViewManager freshViewManager(Application app) {
        ReflectionHelpers.setStaticField(ViewManager.class, "sInstance", null);

        return ViewManager.instance(app);
    }

    /** One queue of the screens that were started, shared by every test of the run: what an earlier one left is out of the way */
    private static void drained() {
        while (started() != null) {
            // nothing
        }
    }

    private static Intent started() {
        return Shadows.shadowOf(RuntimeEnvironment.getApplication()).getNextStartedActivity();
    }

    @Test
    public void theScreenThatOpensTheDetailsIsKeptInItsIntent() {
        drained();
        Screen screen = Robolectric.buildActivity(Screen.class).setup().get();
        Intent opened = openedFrom(screen);

        assertNotNull(opened);
        assertEquals(UtubotFilmsBrowse.DETAILS_ACTIVITY, opened.getComponent().getClassName());
        assertEquals(Screen.class.getName(), opened.getStringExtra(UtubotFilmBack.EXTRA_PARENT));
    }

    /** The context of a card is a wrapper of its screen: the screen is still the one Back returns to */
    @Test
    public void aScreenBehindAWrapperIsTheOpener() {
        Screen screen = Robolectric.buildActivity(Screen.class).setup().get();
        Intent opened = UtubotFilmBack.withParent(new Intent().setClassName(screen, UtubotFilmsBrowse.DETAILS_ACTIVITY),
                new ContextThemeWrapper(screen, 0));

        assertEquals(Screen.class.getName(), opened.getStringExtra(UtubotFilmBack.EXTRA_PARENT));
    }

    @Test
    public void backReturnsToTheScreenThatOpenedTheDetails() {
        drained();
        Screen screen = Robolectric.buildActivity(Screen.class).setup().get();
        Intent back = UtubotFilmBack.backTo(screen, openedFrom(screen));

        assertNotNull("Back must return to the list, not close the app", back);
        assertEquals(Screen.class.getName(), back.getComponent().getClassName());
        assertTrue((back.getFlags() & Intent.FLAG_ACTIVITY_REORDER_TO_FRONT) != 0);
        assertTrue((back.getFlags() & Intent.FLAG_ACTIVITY_NEW_TASK) != 0);
    }

    /** Back on the details screen ends it and shows the screen that opened it */
    @Test
    public void backEndsTheDetailsScreenAndShowsItsOpener() {
        drained();
        Screen screen = Robolectric.buildActivity(Screen.class).setup().get();
        Details details = Robolectric.buildActivity(Details.class, openedFrom(screen)).setup().get();

        UtubotFilmBack.back(details);

        assertTrue(details.isFinishing());
        Intent back = started();
        assertNotNull("Back must show the screen that opened the details, not close the app", back);
        assertEquals(Screen.class.getName(), back.getComponent().getClassName());
    }

    /** Nobody recorded an opener (a launcher, a debug harness, an intent from an older build): the app's own screen is shown */
    @Test
    public void backWithoutAnOpenerEndsTheDetailsScreenAndShowsTheAppsOwn() {
        drained();
        Application app = RuntimeEnvironment.getApplication();
        freshViewManager(app).setRoot(Screen.class);
        Details details = Robolectric.buildActivity(Details.class, new Intent()).setup().get();

        UtubotFilmBack.back(details);

        assertTrue(details.isFinishing());
        Intent shown = started();
        assertNotNull("Back must show a screen of the app, not close it", shown);
        assertEquals(Screen.class.getName(), shown.getComponent().getClassName());
    }

    /** The opener is a screen this build does not have (an extra of an older one): Back shows the app's own screen, it does not fail */
    @Test
    public void anOpenerThisBuildCannotStartShowsTheAppsOwnScreen() {
        drained();
        Application app = RuntimeEnvironment.getApplication();
        freshViewManager(app).setRoot(Screen.class);
        Intent opened = new Intent().putExtra(UtubotFilmBack.EXTRA_PARENT, "com.liskovsoft.smartyoutubetv2.tv.utubot.films.Gone");
        StaleOpenerDetails details = Robolectric.buildActivity(StaleOpenerDetails.class, opened).setup().get();

        UtubotFilmBack.back(details);

        assertTrue(details.isFinishing());
        Intent shown = started();
        assertNotNull("Back must show a screen of the app, not fail on the opener", shown);
        assertEquals(Screen.class.getName(), shown.getComponent().getClassName());
    }

    /** The developer entry keeps the settings screen it was opened from; the settings it needs are put back, the next test reads none */
    @Test
    public void theDeveloperEntryKeepsTheSettingsScreen() {
        if (!UtubotSettings.isBuiltIn()) {
            return;
        }

        Screen screen = Robolectric.buildActivity(Screen.class).setup().get();
        UtubotSettings settings = UtubotSettings.instance(screen);
        String url = settings.getFilmsAddonUrl();
        String id = settings.getFilmsImdbId();

        try {
            settings.setFilmsAddonUrl("https://addon.example/realdebrid={token}");
            settings.setFilmsImdbId("tt0944947");

            Intent back = UtubotFilmBack.backTo(screen, UtubotFilmsDeveloperPresenter.instance(screen).filmsIntent());

            assertNotNull(back);
            assertEquals(Screen.class.getName(), back.getComponent().getClassName());
        } finally {
            settings.setFilmsAddonUrl(url);
            settings.setFilmsImdbId(id);
        }
    }

    /** Nobody recorded an opener (a launcher, a debug harness, an intent from an older build): there is no screen to bring to the front */
    @Test
    public void noOpenerMeansNoScreenToReturnTo() {
        Screen screen = Robolectric.buildActivity(Screen.class).setup().get();

        assertNull(UtubotFilmBack.backTo(screen, null));
        assertNull(UtubotFilmBack.backTo(screen, new Intent()));
        assertNull(UtubotFilmBack.backTo(screen, new Intent().putExtra(UtubotFilmBack.EXTRA_PARENT, "")));
        assertNull(UtubotFilmBack.backTo(null, new Intent().putExtra(UtubotFilmBack.EXTRA_PARENT, Screen.class.getName())));
    }

    /** The opener is not a screen of the app (a service, the application context): nothing is recorded and Back falls back */
    @Test
    public void anOpenerThatIsNotAScreenIsNotRecorded() {
        Intent opened = UtubotFilmBack.withParent(new Intent().setClassName(RuntimeEnvironment.getApplication(),
                UtubotFilmsBrowse.DETAILS_ACTIVITY), RuntimeEnvironment.getApplication());

        assertNull(opened.getStringExtra(UtubotFilmBack.EXTRA_PARENT));
        assertNull(UtubotFilmBack.backTo(RuntimeEnvironment.getApplication(), opened));
    }
}
