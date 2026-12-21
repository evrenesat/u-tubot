package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.app.Activity;
import android.app.Application;
import android.content.Context;
import android.content.Intent;
import android.view.ContextThemeWrapper;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;

import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.Shadows;
import org.robolectric.annotation.Config;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

/**
 * The film details screen opens in a task of its own and carries the screen that opened it, so its Back goes back there and not to the
 * system: left to the system it ended the app on the owner's TV (UTB-1258), the way the player's did before #310.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28, application = Application.class)
public class UtubotFilmsBrowseTest {
    public static class Screen extends Activity {
    }

    public static class ParentScreen extends Activity {
    }

    private final Application app = RuntimeEnvironment.getApplication();

    @Before
    public void drain() {
        while (started(app) != null) { }
    }

    private Video poster() {
        return UtubotFilmsBrowse.card("movie", "tt1", "One", "http://p/1.png", "Film", 0f);
    }

    private Intent started(Activity activity) {
        return Shadows.shadowOf(activity).getNextStartedActivity();
    }

    private Intent started(Application application) {
        return Shadows.shadowOf(application).getNextStartedActivity();
    }

    @Test
    public void aScreenOpensTheDetailsScreenAndCarriesItself() {
        Screen screen = Robolectric.buildActivity(Screen.class).setup().get();

        UtubotFilmsBrowse.open(screen, poster());

        Intent intent = started(screen);
        assertNotNull("the details screen is started", intent);
        assertEquals(UtubotFilmsBrowse.DETAILS_ACTIVITY, intent.getComponent().getClassName());
        assertEquals("tt1", intent.getStringExtra(UtubotFilmsBrowse.EXTRA_ID));
        assertEquals(Screen.class.getName(), intent.getStringExtra(UtubotFilmsBrowse.EXTRA_PARENT));
        assertTrue("a task of its own, else startActivity refuses", (intent.getFlags() & Intent.FLAG_ACTIVITY_NEW_TASK) != 0);
    }

    @Test
    public void theDetailsScreenIsOpenedWithTheFilmsOwnIdNotItsTitle() {
        Screen screen = Robolectric.buildActivity(Screen.class).setup().get();

        UtubotFilmsBrowse.open(screen, UtubotFilmsBrowse.card("movie", "tt1", "Dune", "http://p/shared.png", "Film", 0f));

        assertEquals("the details screen is opened with the id of the card that was clicked",
                "tt1", started(screen).getStringExtra(UtubotFilmsBrowse.EXTRA_ID));

        UtubotFilmsBrowse.open(screen, UtubotFilmsBrowse.card("movie", "tt2", "Dune", "http://p/shared.png", "Film", 0f));

        assertEquals("a card of the same title and poster opens its own id, never the one before it",
                "tt2", started(screen).getStringExtra(UtubotFilmsBrowse.EXTRA_ID));
    }

    @Test
    public void aScreenBehindItsWrappersIsTheScreenToo() {
        Screen screen = Robolectric.buildActivity(Screen.class).setup().get();
        Context wrapped = new ContextThemeWrapper(new ContextThemeWrapper(screen, android.R.style.Theme), android.R.style.Theme);

        UtubotFilmsBrowse.open(wrapped, poster());

        assertEquals(Screen.class.getName(), started(screen).getStringExtra(UtubotFilmsBrowse.EXTRA_PARENT));
    }

    @Test
    public void aContextWithNoScreenCarriesNoScreen() {
        UtubotFilmsBrowse.open(app, poster());

        Intent intent = started(app);
        assertNotNull("the details screen is started", intent);
        assertTrue("a task of its own, else startActivity refuses", (intent.getFlags() & Intent.FLAG_ACTIVITY_NEW_TASK) != 0);
        assertNull("no screen to go back to", intent.getStringExtra(UtubotFilmsBrowse.EXTRA_PARENT));
    }

    @Test
    public void aCardThatIsNotAFilmOpensNothing() {
        Screen screen = Robolectric.buildActivity(Screen.class).setup().get();
        Video video = new Video();
        video.videoId = "abc";

        UtubotFilmsBrowse.open(screen, video);

        assertNull("no screen is started for a card that is not a film", started(screen));
    }

    @Test
    public void backGoesToTheScreenThatOpenedItAsItWasAndFinishesThisOne() {
        Screen screen = Robolectric.buildActivity(Screen.class).setup().get();

        assertTrue(UtubotFilmsBrowse.goBack(screen, ParentScreen.class.getName()));

        Intent intent = started(screen);
        assertNotNull("the screen that opened it is started, not left to the system", intent);
        assertEquals(ParentScreen.class.getName(), intent.getComponent().getClassName());
        assertTrue("brought to the front as it is, its row and position kept",
                (intent.getFlags() & Intent.FLAG_ACTIVITY_REORDER_TO_FRONT) != 0);
        assertTrue("this screen is finished", screen.isFinishing());
    }

    @Test
    public void backWithNoScreenIsTheSystemsOwn() {
        Screen screen = Robolectric.buildActivity(Screen.class).setup().get();

        assertFalse(UtubotFilmsBrowse.goBack(screen, null));
        assertFalse(UtubotFilmsBrowse.goBack(screen, ""));
        assertNull("nothing is started", started(screen));
        assertFalse("nothing is finished", screen.isFinishing());
    }
}