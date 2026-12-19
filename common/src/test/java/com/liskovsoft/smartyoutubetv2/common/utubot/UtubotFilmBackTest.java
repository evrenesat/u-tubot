package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.app.Activity;
import android.content.Intent;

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

    private static Intent openedFrom(Screen screen) {
        UtubotFilmsBrowse.open(screen, UtubotFilmsBrowse.card("movie", "tt1", "One", "", "Film", 0f));

        return Shadows.shadowOf(screen).getNextStartedActivity();
    }

    @Test
    public void theScreenThatOpensTheDetailsIsKeptInItsIntent() {
        Screen screen = Robolectric.buildActivity(Screen.class).setup().get();
        Intent opened = openedFrom(screen);

        assertNotNull(opened);
        assertEquals(UtubotFilmsBrowse.DETAILS_ACTIVITY, opened.getComponent().getClassName());
        assertEquals(Screen.class.getName(), opened.getStringExtra(UtubotFilmBack.EXTRA_PARENT));
    }

    @Test
    public void backReturnsToTheScreenThatOpenedTheDetails() {
        Screen screen = Robolectric.buildActivity(Screen.class).setup().get();
        Intent back = UtubotFilmBack.backTo(screen, openedFrom(screen));

        assertNotNull("Back must return to the list, not close the app", back);
        assertEquals(Screen.class.getName(), back.getComponent().getClassName());
        assertTrue((back.getFlags() & Intent.FLAG_ACTIVITY_REORDER_TO_FRONT) != 0);
        assertTrue((back.getFlags() & Intent.FLAG_ACTIVITY_NEW_TASK) != 0);
    }

    @Test
    public void theDeveloperEntryKeepsTheSettingsScreen() {
        if (!UtubotSettings.isBuiltIn()) {
            return;
        }

        Screen screen = Robolectric.buildActivity(Screen.class).setup().get();
        UtubotSettings settings = UtubotSettings.instance(screen);
        settings.setFilmsAddonUrl("https://addon.example/realdebrid={token}");
        settings.setFilmsImdbId("tt0944947");

        Intent back = UtubotFilmBack.backTo(screen, UtubotFilmsDeveloperPresenter.instance(screen).filmsIntent());

        assertNotNull(back);
        assertEquals(Screen.class.getName(), back.getComponent().getClassName());
    }

    /** Nobody recorded an opener (a launcher, a debug harness, an intent from an older build): the caller goes to the app's own screen */
    @Test
    public void backWithoutAnOpenerIsLeftToTheAppsOwnScreen() {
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