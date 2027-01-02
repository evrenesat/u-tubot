package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.app.Activity;
import android.app.Application;
import android.content.Context;
import android.content.Intent;
import android.view.ContextThemeWrapper;

import androidx.annotation.Nullable;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;

import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.Shadows;
import org.robolectric.annotation.Config;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;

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
    public void theCardWithAScoreCarriesTheImdbNumberAndItsYear() {
        Video card = UtubotFilmsBrowse.card("movie", "tt0111161", "The Shawshank Redemption", "http://p/a.png", "Film", 0f,
                new UtubotFilmRatings.Score(9.3, 91, 87, 0), "1994");

        assertEquals("1994", card.filmCard.year);
        assertEquals(9.3, card.filmCard.imdb, 0.0001);
        assertEquals("IMDb 9.3 · 91%", card.badge);

        Video plain = UtubotFilmsBrowse.card("movie", "tt1", "One", "http://p/1.png", "Film", 0f);

        assertEquals("a card of a title the catalogue gives no year for keeps an empty one", "", plain.filmCard.year);
        assertEquals(0, plain.filmCard.imdb, 0.0001);
        assertNull(plain.badge);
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

    // The Continue watching row: the server's list while its copy is fresh, this TV's local rule as the fallback (UTB-793-2)
    private static final long MINUTE = 60_000L;
    private static final long NOW = 1_700_000_000_000L;
    /** The server's answer: a film in progress, a series on its next episode and a finished series with no episode list */
    private static final String SERVER = "{\"seq\":9,\"items\":["
            + "{\"title_id\":\"tt1\",\"type\":\"movie\",\"name\":\"One\",\"poster\":\"http://p/1.png\",\"kind\":\"resume\",\"id\":\"tt1\","
            + "\"season\":0,\"episode\":0,\"episode_title\":\"\",\"position_ms\":1200000,\"duration_ms\":6000000,\"updated_ms\":3,\"device\":\"Den\","
            + "\"reason\":null},"
            + "{\"title_id\":\"tt5\",\"type\":\"series\",\"name\":\"Show\",\"poster\":\"http://p/5.png\",\"kind\":\"next\",\"id\":\"tt5:2:13\","
            + "\"season\":2,\"episode\":13,\"episode_title\":\"The One\",\"position_ms\":0,\"duration_ms\":0,\"updated_ms\":2,\"device\":\"Den\","
            + "\"reason\":null},"
            + "{\"title_id\":\"tt6\",\"type\":\"series\",\"name\":\"Other\",\"poster\":\"\",\"kind\":\"finished_unknown\",\"id\":\"tt6:3:4\","
            + "\"season\":3,\"episode\":4,\"episode_title\":\"\",\"position_ms\":2700000,\"duration_ms\":2700000,\"updated_ms\":1,\"device\":\"Stremio\","
            + "\"reason\":\"episodes_unknown\"}],\"hidden\":[],\"episodes\":{\"tt5\":[{\"season\":2,\"episode\":12,\"name\":\"Twelve\","
            + "\"released_ms\":1},{\"season\":2,\"episode\":13,\"name\":\"The One\",\"released_ms\":2}]}}";

    /** This TV's progress stores, empty: one test never sees another's titles */
    private void forgetProgress() {
        for (String prefs : new String[] {"utubot_films_progress", "utubot_films_progress_sync", "utubot_films_episodes",
                "utubot_films_episode_times", "utubot_films_dismissed"}) {
            app.getSharedPreferences(prefs, Context.MODE_PRIVATE).edit().clear().commit();
        }
    }

    /** Every store this row reads, empty */
    private void forget() {
        forgetProgress();
        app.getSharedPreferences("utubot_films_watchlist", Context.MODE_PRIVATE).edit().clear().commit();
        app.getSharedPreferences("utubot_films_continue", Context.MODE_PRIVATE).edit().clear().commit();
        app.getSharedPreferences("utubot_film_states", Context.MODE_PRIVATE).edit().clear().commit();
    }

    /** This TV's copy of the server's answer, fetched at {@code fetchedAt} */
    private UtubotFilmsContinue copy(String body, long fetchedAt) {
        app.getSharedPreferences("utubot_films_continue", Context.MODE_PRIVATE).edit()
                .putString("body", body).putString("etag", "\"list-1\"").putLong("fetched_at", fetchedAt).commit();

        return UtubotFilmsContinue.load(app);
    }

    /** The Continue watching row's cards as {@code id|name|line under the name}, the other rows left out */
    private List<String> shown(List<UtubotFilmsBrowse.RowData> rows) {
        List<String> shown = new ArrayList<>();

        for (UtubotFilmsBrowse.RowData row : rows) {
            if (!UtubotFilmsBrowse.ROW_CONTINUE.equals(row.title)) {
                continue;
            }

            for (Video card : row.cards) {
                shown.add(card.filmCard.id + "|" + card.title + "|" + card.secondTitle);
            }
        }

        return shown;
    }

    private List<UtubotFilmsBrowse.RowData> rows(UtubotFilmsProgress progress, UtubotFilmsWatchlist watchlist,
                                                 @Nullable UtubotFilmsContinue server) {
        return UtubotFilmsBrowse.libraryRows(progress, watchlist, null, NOW, Collections.emptyMap(), server);
    }

    private List<UtubotFilmsBrowse.RowData> rows(UtubotFilmsProgress progress, UtubotFilmsWatchlist watchlist,
                                                 @Nullable UtubotFilmStates states, @Nullable UtubotFilmsContinue server) {
        return UtubotFilmsBrowse.libraryRows(progress, watchlist, states, NOW, Collections.emptyMap(), server);
    }

    @Test
    public void theLocalRuleWordsItsCardsTheWayItAlwaysHas() {
        forget();
        UtubotFilmsProgress progress = new UtubotFilmsProgress(app);
        progress.save("tt1", "movie", "tt1", "One", "http://p/1.png", 0, 0, 40 * MINUTE, 100 * MINUTE, NOW);
        progress.rememberEpisodes("tt9", Arrays.asList(new UtubotFilmsCatalog.Episode(1, 1, "Premiere"),
                new UtubotFilmsCatalog.Episode(1, 2, "Back and Back"),
                new UtubotFilmsCatalog.Episode(2, 1, "Not aired yet", NOW + 24 * 60 * MINUTE)), NOW);
        progress.save("tt9:1:1", "series", "tt9", "Show", "", 1, 1, 44 * MINUTE, 45 * MINUTE, NOW - MINUTE);
        progress.save("tt8:1:1", "series", "tt8", "Other", "", 1, 1, 44 * MINUTE, 45 * MINUTE, NOW - 2 * MINUTE);

        assertEquals("pinned: a resume, a next and a finished_unknown, newest first",
                Arrays.asList("tt1|One|1 h left", "tt9|Show|Next: S01E02 Back and Back", "tt8|Other|S01E01 finished"),
                shown(rows(progress, new UtubotFilmsWatchlist(app), null)));
    }

    @Test
    public void aFreshCopyShowsTheNextEpisodeWithNoEpisodeListOfItsOwn() {
        forget();
        UtubotFilmsContinue server = copy(SERVER, NOW);

        assertTrue(server.isFresh(NOW));
        assertEquals(Arrays.asList("tt1|One|1 h 20 min left", "tt5|Show|Next: S02E13 The One", "tt6|Other|S03E04 finished"),
                shown(rows(new UtubotFilmsProgress(app), new UtubotFilmsWatchlist(app), server)));
    }

    @Test
    public void aCopyOlderThanSixHoursIsNotDrawnAndTheLocalRuleTakesOver() {
        forget();
        UtubotFilmsProgress progress = new UtubotFilmsProgress(app);
        progress.save("tt1", "movie", "tt1", "One", "", 0, 0, 40 * MINUTE, 100 * MINUTE, NOW);

        assertFalse("a copy from before the span is not usable", copy(SERVER, NOW - UtubotFilmsContinue.FRESH_MS - 1).isFresh(NOW));
        assertEquals(Collections.singletonList("tt1|One|1 h left"),
                shown(rows(progress, new UtubotFilmsWatchlist(app), copy(SERVER, NOW - UtubotFilmsContinue.FRESH_MS - 1))));
        assertTrue("a copy at the edge of the span is still drawn", copy(SERVER, NOW - UtubotFilmsContinue.FRESH_MS).isFresh(NOW));
    }

    @Test
    public void twoTvsWithTheSameCopyDrawTheSameCards() {
        forget();
        UtubotFilmsContinue server = copy(SERVER, NOW);
        UtubotFilmsProgress den = new UtubotFilmsProgress(app);
        den.save("tt7", "movie", "tt7", "Seven", "", 0, 0, 40 * MINUTE, 100 * MINUTE, NOW);
        List<String> fromDen = shown(rows(den, new UtubotFilmsWatchlist(app), server));

        forgetProgress();
        UtubotFilmsProgress livingRoom = new UtubotFilmsProgress(app);
        livingRoom.save("tt8", "series", "tt8", "Other", "", 1, 1, 44 * MINUTE, 45 * MINUTE, NOW);

        assertEquals("the same answer on both TVs, whatever this TV watched", fromDen,
                shown(rows(livingRoom, new UtubotFilmsWatchlist(app), server)));
    }

    @Test
    public void aQueuedLocalChangeReplacesTheServersCardAndARemovedTitleLeaves() {
        forget();
        UtubotFilmsProgress progress = new UtubotFilmsProgress(app);
        progress.save("tt1", "movie", "tt1", "One", "http://p/1.png", 0, 0, 50 * MINUTE, 100 * MINUTE, NOW);
        progress.removeFromContinue("tt6", NOW);
        UtubotFilmsContinue server = copy(SERVER, NOW);

        assertEquals("the queued position wins and the removed title is out until the server takes it",
                Arrays.asList("tt1|One|50 min left", "tt5|Show|Next: S02E13 The One"),
                shown(rows(progress, new UtubotFilmsWatchlist(app), server)));
    }

    @Test
    public void twoTvsWithTheSameServerAnswerShareTheEpisodeCache() {
        forget();
        UtubotFilmsContinue server = copy(SERVER, NOW);
        UtubotFilmsProgress den = new UtubotFilmsProgress(app);
        List<String> fromDen = shown(rows(den, new UtubotFilmsWatchlist(app), server));
        long denAt = den.episodesStoredAt("tt5");

        forgetProgress();
        UtubotFilmsProgress livingRoom = new UtubotFilmsProgress(app);
        List<String> fromLivingRoom = shown(rows(livingRoom, new UtubotFilmsWatchlist(app), server));

        assertEquals("the same answer draws the same cards on both TVs", fromDen, fromLivingRoom);
        assertTrue("both TVs filled their episode cache from the answer", denAt > 0 && livingRoom.episodesStoredAt("tt5") > 0);
        assertEquals("the server episode names are the same on both TVs",
                den.episodeName("tt5", 2, 13), livingRoom.episodeName("tt5", 2, 13));
        assertEquals("The One", den.episodeName("tt5", 2, 13));
    }

    @Test
    public void theStremioResumeListIsNotAppendedWhenTheServersCopyIsDrawn() {
        forget();
        UtubotStremioClient.ImportedItem stremio = new UtubotStremioClient.ImportedItem("tt7", "movie", "tt7", "Seven", "", 0, 0,
                20 * MINUTE, false, NOW, 90 * MINUTE, 1);
        UtubotFilmsWatchlist watchlist = new UtubotFilmsWatchlist(app);
        watchlist.apply(new UtubotStremioClient.ImportResult(1, 1, 0, 0, Collections.singletonList(stremio),
                Collections.singletonList(stremio), true));
        UtubotFilmsContinue server = copy(SERVER, NOW);

        assertEquals("the server's cards only: it already holds Stremio's rows",
                Arrays.asList("tt1|One|1 h 20 min left", "tt5|Show|Next: S02E13 The One", "tt6|Other|S03E04 finished"),
                shown(rows(new UtubotFilmsProgress(app), watchlist, server)));
        assertEquals("the fallback still appends Stremio's own row", Collections.singletonList("tt7|Seven|"),
                shown(rows(new UtubotFilmsProgress(app), watchlist, null)));
    }

    @Test
    public void aFreshServerCopyDoesNotMergeThisTvsWatchedStates() {
        forget();
        UtubotFilmsProgress progress = new UtubotFilmsProgress(app);
        progress.save("tt1", "movie", "tt1", "One", "http://p/1.png", 0, 0, 50 * MINUTE, 100 * MINUTE, NOW);
        UtubotFilmStates states = new UtubotFilmStates(app);
        states.set("tt1", "", UtubotFilmStates.WATCHED, true, "movie", "One", "http://p/1.png", NOW);
        UtubotFilmsContinue server = copy(SERVER, NOW);

        assertEquals("the server's watched set is the authority, not this TV's watched-state store",
                Arrays.asList("tt1|One|50 min left", "tt5|Show|Next: S02E13 The One", "tt6|Other|S03E04 finished"),
                shown(rows(progress, new UtubotFilmsWatchlist(app), states, server)));
    }

    @Test
    public void aFreshServerCopyDrawsAQueuedTitleWithTheServersWatchedIds() {
        forget();
        UtubotFilmsProgress progress = new UtubotFilmsProgress(app);
        progress.save("tt1", "movie", "tt1", "One", "http://p/1.png", 0, 0, 50 * MINUTE, 100 * MINUTE, NOW);
        UtubotFilmsContinue server = copy(SERVER.replace("\"hidden\":[]", "\"hidden\":[],\"watched_ids\":[\"tt1\"]"), NOW);

        assertEquals("the server marked the film watched, so the queued local card is finished and leaves",
                Arrays.asList("tt5|Show|Next: S02E13 The One", "tt6|Other|S03E04 finished"),
                shown(rows(progress, new UtubotFilmsWatchlist(app), server)));
    }

    @Test
    public void twoTvsAgreeAfterOneSyncRoundEvenWhenOneMarkedAWatchedTitle() {
        forget();
        String afterSync = "{\"seq\":10,\"items\":["
                + "{\"title_id\":\"tt5\",\"type\":\"series\",\"name\":\"Show\",\"poster\":\"http://p/5.png\",\"kind\":\"next\",\"id\":\"tt5:2:13\","
                + "\"season\":2,\"episode\":13,\"episode_title\":\"The One\",\"position_ms\":0,\"duration_ms\":0,\"updated_ms\":2,\"device\":\"Den\","
                + "\"reason\":null},"
                + "{\"title_id\":\"tt6\",\"type\":\"series\",\"name\":\"Other\",\"poster\":\"\",\"kind\":\"finished_unknown\",\"id\":\"tt6:3:4\","
                + "\"season\":3,\"episode\":4,\"episode_title\":\"\",\"position_ms\":2700000,\"duration_ms\":2700000,\"updated_ms\":1,\"device\":\"Stremio\","
                + "\"reason\":\"episodes_unknown\"}],"
                + "\"hidden\":[{\"title_id\":\"tt1\",\"name\":\"One\",\"reason\":\"film_finished\"}],"
                + "\"episodes\":{\"tt5\":[{\"season\":2,\"episode\":12,\"name\":\"Twelve\",\"released_ms\":1},"
                + "{\"season\":2,\"episode\":13,\"name\":\"The One\",\"released_ms\":2}]},\"watched_ids\":[\"tt1\"]}";
        UtubotFilmsProgress den = new UtubotFilmsProgress(app);
        den.save("tt1", "movie", "tt1", "One", "http://p/1.png", 0, 0, 40 * MINUTE, 100 * MINUTE, NOW);
        UtubotFilmStates denStates = new UtubotFilmStates(app);
        denStates.set("tt1", "", UtubotFilmStates.WATCHED, true, "movie", "One", "http://p/1.png", NOW);
        UtubotFilmsContinue server = copy(afterSync, NOW);
        den.clearPending(Collections.singletonList("tt1"), Long.MAX_VALUE);
        List<String> fromDen = shown(rows(den, new UtubotFilmsWatchlist(app), denStates, server));

        forgetProgress();
        app.getSharedPreferences("utubot_film_states", Context.MODE_PRIVATE).edit().clear().commit();
        UtubotFilmsProgress livingRoom = new UtubotFilmsProgress(app);
        List<String> fromLivingRoom = shown(rows(livingRoom, new UtubotFilmsWatchlist(app), new UtubotFilmStates(app), server));

        assertEquals("the same server answer draws the same Continue row on both TVs",
                Arrays.asList("tt5|Show|Next: S02E13 The One", "tt6|Other|S03E04 finished"), fromDen);
        assertEquals(fromDen, fromLivingRoom);
    }

    @Test
    public void theLocalFallbackUsesThisTvsWatchedStatesAsBefore() {
        forget();
        UtubotFilmsProgress progress = new UtubotFilmsProgress(app);
        progress.rememberEpisodes("tt9", Arrays.asList(new UtubotFilmsCatalog.Episode(1, 1, "Premiere"),
                new UtubotFilmsCatalog.Episode(1, 2, "Back and Back")), NOW);
        progress.save("tt9:1:1", "series", "tt9", "Show", "", 1, 1, 10 * MINUTE, 45 * MINUTE, NOW - MINUTE);
        UtubotFilmStates states = new UtubotFilmStates(app);
        states.set("tt9", "tt9:1:1", UtubotFilmStates.WATCHED, true, "series", "Show", "", NOW - MINUTE);

        assertEquals("with no fresh server copy the local watched state finishes the episode and gives the next card",
                Collections.singletonList("tt9|Show|Next: S01E02 Back and Back"),
                shown(rows(progress, new UtubotFilmsWatchlist(app), states, null)));
    }
}