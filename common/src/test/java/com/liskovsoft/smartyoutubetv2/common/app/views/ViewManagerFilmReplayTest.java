package com.liskovsoft.smartyoutubetv2.common.app.views;

import android.app.Activity;
import android.content.Intent;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.PlaybackPresenter;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmBack;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmPlay;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsBrowse;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.Shadows;
import org.robolectric.annotation.Config;

import java.lang.reflect.Field;
import java.lang.ref.WeakReference;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNotEquals;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertTrue;

/**
 * Two films in a row (#300): the player of the first leaves the stack of screens when it finishes, so starting the player for the next
 * one is not skipped as "already on top". And the way back out of a film (UTB-1257): the player to its details screen, the details screen
 * to the screen that opened it, never to the end of the app.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class ViewManagerFilmReplayTest {
    public static class PlayerActivity extends Activity {
    }

    public static class DetailsActivity extends Activity {
    }

    /** One of the app's screens that opens the details (a browse or a search screen) */
    public static class Screen extends Activity {
    }

    @Test
    public void thePlayerOfAFilmLeavesTheStackWhenItFinishes() throws Exception {
        ViewManager manager = ViewManager.instance(RuntimeEnvironment.getApplication());
        manager.register(PlaybackView.class, PlayerActivity.class);

        for (int play = 0; play < 2; play++) {
            PlayerActivity player = Robolectric.buildActivity(PlayerActivity.class).create().get();
            manager.addTop(player);
            assertEquals(PlaybackView.class, manager.getTopView());

            setPlayingVideo(Video.fromFilm(new UtubotFilmPlay("tt1:1:" + play, "series", "tt1", "Show", null, 1, play, "https://h/e.mkv", "Show", 0, 0)));
            manager.startParentView(player);

            assertNotEquals("play " + play, PlaybackView.class, manager.getTopView());
        }
    }

    @Test
    public void backFromAFilmReturnsToItsDetailsScreenAfterOneFilmAndAfterTwo() throws Exception {
        ViewManager manager = ViewManager.instance(RuntimeEnvironment.getApplication());
        manager.register(PlaybackView.class, PlayerActivity.class);
        manager.setFilmParent(DetailsActivity.class);

        for (int play = 0; play < 2; play++) {
            PlayerActivity player = Robolectric.buildActivity(PlayerActivity.class).create().get();
            manager.addTop(player);
            drained();
            setPlayingVideo(Video.fromFilm(new UtubotFilmPlay("tt1:1:" + play, "series", "tt1", "Show", null, 1, play, "https://h/e.mkv", "Show", 0, 0)));

            manager.startParentView(player);

            Intent toDetails = started();
            assertNotNull("play " + play + ": Back must start the details screen, not leave the app", toDetails);
            assertEquals(DetailsActivity.class.getName(), toDetails.getComponent().getClassName());
            assertTrue((toDetails.getFlags() & Intent.FLAG_ACTIVITY_REORDER_TO_FRONT) != 0);
        }
    }

    /** UTB-1257: after a film, Back on the details screen returns to the screen that opened it (the Films row), it does not close the app */
    @Test
    public void backFromTheDetailsAfterPlaybackReturnsToTheScreenThatOpenedIt() throws Exception {
        ViewManager manager = ViewManager.instance(RuntimeEnvironment.getApplication());
        manager.register(PlaybackView.class, PlayerActivity.class);
        drained();

        Screen screen = Robolectric.buildActivity(Screen.class).setup().get();
        UtubotFilmsBrowse.open(screen, UtubotFilmsBrowse.card("movie", "tt1", "One", "", "Film", 0f));
        Intent opened = started();
        assertNotNull(opened);

        manager.setFilmParent(DetailsActivity.class); // what the details screen does before it opens the player
        PlayerActivity player = Robolectric.buildActivity(PlayerActivity.class).create().get();
        manager.addTop(player);
        drained();
        setPlayingVideo(Video.fromFilm(new UtubotFilmPlay("tt1:1:0", "series", "tt1", "Show", null, 1, 0, "https://h/e.mkv", "Show", 0, 0)));

        manager.startParentView(player); // Back in the player
        assertEquals(DetailsActivity.class.getName(), started().getComponent().getClassName());

        DetailsActivity details = Robolectric.buildActivity(DetailsActivity.class, opened).setup().get();
        UtubotFilmBack.back(details); // Back on the details screen

        assertTrue(details.isFinishing());
        Intent back = started();
        assertNotNull("Back from the details must show the screen that opened it, not close the app", back);
        assertEquals(Screen.class.getName(), back.getComponent().getClassName());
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

    private static void setPlayingVideo(Video video) throws Exception {
        Field field = PlaybackPresenter.class.getDeclaredField("mVideo");
        field.setAccessible(true);
        field.set(PlaybackPresenter.instance(RuntimeEnvironment.getApplication()), new WeakReference<>(video));
    }
}
