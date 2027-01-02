package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;

import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import java.io.IOException;
import java.util.Arrays;
import java.util.List;
import java.util.concurrent.atomic.AtomicReference;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;
import static org.junit.Assert.fail;

/** The server's Continue watching list on this TV: what a refresh parses, what it keeps, and what a failure leaves. */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotFilmsContinueTest {
    private static final String ETAG = "\"list-1\"";
    private static final String BODY = "{\"seq\":42,\"generated_ms\":1700000000000,\"more\":false,\"items\":["
            + "{\"title_id\":\"tt0112442\",\"type\":\"movie\",\"name\":\"One\",\"poster\":\"https://p/1.jpg\",\"kind\":\"resume\",\"id\":\"tt0112442\",\"season\":0,\"episode\":0,\"episode_title\":\"\",\"position_ms\":1200000,\"duration_ms\":6000000,\"updated_ms\":1699999000000,\"device\":\"Living room\",\"reason\":null},"
            + "{\"title_id\":\"tt0573315\",\"type\":\"series\",\"name\":\"Show\",\"poster\":\"https://p/2.jpg\",\"kind\":\"next\",\"id\":\"tt0573315:1:13\",\"season\":1,\"episode\":13,\"episode_title\":\"The One\",\"position_ms\":0,\"duration_ms\":0,\"updated_ms\":1699998000000,\"device\":\"Den\",\"reason\":null},"
            + "{\"title_id\":\"tt0096697\",\"type\":\"series\",\"name\":\"Other\",\"poster\":\"\",\"kind\":\"finished_unknown\",\"id\":\"tt0096697:2:12\",\"season\":2,\"episode\":12,\"episode_title\":\"\",\"position_ms\":2700000,\"duration_ms\":2700000,\"updated_ms\":1699997000000,\"device\":\"Stremio\",\"reason\":\"episodes_unknown\"}"
            + "],\"hidden\":[{\"title_id\":\"tt0111161\",\"name\":\"Shawshank\",\"reason\":\"film_finished\"}]}";
    private UtubotFilmsContinue mContinue;

    @Before
    public void setUp() {
        Context context = RuntimeEnvironment.application;
        context.getSharedPreferences("utubot_films_continue", Context.MODE_PRIVATE).edit().clear().commit();
        mContinue = new UtubotFilmsContinue(context);
    }

    private static UtubotFilmsContinue.Source source(String body, String etag) {
        return ifNoneMatch -> new UtubotClient.ContinueCache(body, etag, false);
    }

    @Test
    public void aCardWordsItsKindInTheLineUnderItsName() throws Exception {
        UtubotFilmsContinue.Parsed parsed = UtubotFilmsContinue.parse(BODY);

        UtubotFilmsContinue.Card resume = parsed.items.get(0);
        assertEquals("1 h 20 min left", resume.subtitle());
        assertEquals(0.2f, resume.share(), 0.0001f);

        UtubotFilmsContinue.Card next = parsed.items.get(1);
        assertEquals("Next: S01E13 The One", next.subtitle());
        assertEquals("an episode that has not been started shows no progress bar", 0f, next.share(), 0f);

        UtubotFilmsContinue.Card finished = parsed.items.get(2);
        assertEquals("S02E12 finished", finished.subtitle());
        assertEquals(1f, finished.share(), 0.0001f);
    }

    @Test
    public void aKindTheTvDoesNotKnowReadsAsAnEpisodeInProgress() throws Exception {
        String body = "{\"seq\":1,\"items\":[{\"title_id\":\"tt1\",\"type\":\"series\",\"name\":\"One\",\"kind\":\"later\","
                + "\"id\":\"tt1:1:2\",\"season\":1,\"episode\":2,\"episode_title\":\"\",\"position_ms\":900000,"
                + "\"duration_ms\":2700000,\"updated_ms\":0,\"device\":\"\",\"reason\":null}],\"hidden\":[]}";

        UtubotFilmsContinue.Card card = UtubotFilmsContinue.parse(body).items.get(0);

        assertEquals("S01E02 - 30 min left", card.subtitle());
    }

    @Test
    public void theFilmsRowDrawsTheServersListWithItsSeries() throws Exception {
        Context context = RuntimeEnvironment.application;
        context.getSharedPreferences("utubot_films_progress", Context.MODE_PRIVATE).edit().clear().commit();
        context.getSharedPreferences("utubot_films_watchlist", Context.MODE_PRIVATE).edit().clear().commit();
        mContinue.refresh(source(BODY, ETAG));

        List<UtubotFilmsBrowse.RowData> rows = UtubotFilmsBrowse.libraryRows(new UtubotFilmsProgress(context),
                new UtubotFilmsWatchlist(context), null, System.currentTimeMillis(), java.util.Collections.emptyMap(),
                UtubotFilmsContinue.load(context));

        assertEquals(1, rows.size());
        assertEquals(UtubotFilmsBrowse.ROW_CONTINUE, rows.get(0).title);
        assertEquals("the server's order, films and series alike", 3, rows.get(0).cards.size());

        Video film = rows.get(0).cards.get(0);
        assertEquals("tt0112442", film.filmCard.id);
        assertEquals("1 h 20 min left", film.secondTitle);
        assertEquals(20f, film.percentWatched, 0.01f);

        Video series = rows.get(0).cards.get(1);
        assertEquals("tt0573315", series.filmCard.id);
        assertEquals("Next: S01E13 The One", series.secondTitle);
        assertEquals("the card carries the episode the details screen opens", 1, series.filmCard.season);
        assertEquals(13, series.filmCard.episode);
        assertEquals("an episode that has not been started shows no progress bar", -1f, series.percentWatched, 0f);

        Video unknown = rows.get(0).cards.get(2);
        assertEquals("S02E12 finished", unknown.secondTitle);
        assertEquals(2, unknown.filmCard.season);
        assertEquals(12, unknown.filmCard.episode);
    }

    @Test
    public void withoutAServerListTheFilmsRowKeepsTheLocalRule() {
        Context context = RuntimeEnvironment.application;
        context.getSharedPreferences("utubot_films_progress", Context.MODE_PRIVATE).edit().clear().commit();
        context.getSharedPreferences("utubot_films_watchlist", Context.MODE_PRIVATE).edit().clear().commit();
        UtubotFilmsProgress progress = new UtubotFilmsProgress(context);
        progress.save("tt1", "movie", "tt1", "One", "", 0, 0, 40 * 60_000, 100 * 60_000, 1);

        List<UtubotFilmsBrowse.RowData> rows = UtubotFilmsBrowse.libraryRows(progress,
                new UtubotFilmsWatchlist(context), null, 0, java.util.Collections.emptyMap(), null);

        assertEquals(1, rows.size());
        assertEquals("tt1", rows.get(0).cards.get(0).filmCard.id);
        assertEquals("1 h left", rows.get(0).cards.get(0).secondTitle);
    }

    @Test
    public void theCopyIsNullUntilTheServerAnswers() throws IOException {
        assertNull("no answer yet: the row draws the local rule", mContinue.stored());

        mContinue.refresh(source(BODY, ETAG));

        assertEquals(3, new UtubotFilmsContinue(RuntimeEnvironment.application).stored().items.size());
    }

    @Test
    public void parseGivesTheFieldsOfOneCardOfEachKind() throws Exception {
        UtubotFilmsContinue.Parsed parsed = UtubotFilmsContinue.parse(BODY);

        assertEquals(42, parsed.seq);
        assertEquals(1, parsed.hiddenCount);
        assertEquals(3, parsed.items.size());

        UtubotFilmsContinue.Card resume = parsed.items.get(0);
        assertEquals("tt0112442", resume.titleId);
        assertEquals("movie", resume.type);
        assertEquals("One", resume.name);
        assertEquals("https://p/1.jpg", resume.poster);
        assertEquals("resume", resume.kind);
        assertEquals("tt0112442", resume.id);
        assertEquals(0, resume.season);
        assertEquals(0, resume.episode);
        assertEquals("", resume.episodeTitle);
        assertEquals(1200000, resume.positionMs);
        assertEquals(6000000, resume.durationMs);
        assertEquals(1699999000000L, resume.updatedMs);
        assertEquals("Living room", resume.device);
        assertNull(resume.reason);

        UtubotFilmsContinue.Card next = parsed.items.get(1);
        assertEquals("tt0573315", next.titleId);
        assertEquals("series", next.type);
        assertEquals("Show", next.name);
        assertEquals("next", next.kind);
        assertEquals("tt0573315:1:13", next.id);
        assertEquals(1, next.season);
        assertEquals(13, next.episode);
        assertEquals("The One", next.episodeTitle);
        assertEquals(0, next.positionMs);
        assertEquals(0, next.durationMs);
        assertEquals(1699998000000L, next.updatedMs);
        assertEquals("Den", next.device);
        assertNull(next.reason);

        UtubotFilmsContinue.Card finished = parsed.items.get(2);
        assertEquals("tt0096697", finished.titleId);
        assertEquals("finished_unknown", finished.kind);
        assertEquals("tt0096697:2:12", finished.id);
        assertEquals(2, finished.season);
        assertEquals(12, finished.episode);
        assertEquals(2700000, finished.positionMs);
        assertEquals(2700000, finished.durationMs);
        assertEquals("Stremio", finished.device);
        assertEquals("episodes_unknown", finished.reason);
    }

    @Test
    public void parseReadsTheServersWatchedIds() throws Exception {
        String body = "{\"seq\":1,\"items\":[],\"hidden\":[],\"watched_ids\":[\"tt2:1:2\",\"tt1\",\"tt2:1:2\"]}";

        UtubotFilmsContinue.Parsed parsed = UtubotFilmsContinue.parse(body);

        assertEquals(2, parsed.watchedIds.size());
        assertTrue(parsed.watchedIds.contains("tt1"));
        assertTrue(parsed.watchedIds.contains("tt2:1:2"));
    }

    @Test
    public void anUnknownKindAndKeyKeepTheCard() throws Exception {
        String body = "{\"seq\":1,\"items\":[{\"title_id\":\"tt1\",\"type\":\"movie\",\"name\":\"One\",\"kind\":\"later\",\"id\":\"tt1\",\"season\":0,\"episode\":0,\"episode_title\":\"\",\"position_ms\":0,\"duration_ms\":0,\"updated_ms\":0,\"device\":\"\",\"reason\":null,\"future_key\":\"x\"}],\"hidden\":[]}";

        UtubotFilmsContinue.Parsed parsed = UtubotFilmsContinue.parse(body);

        assertEquals(1, parsed.items.size());
        assertEquals("later", parsed.items.get(0).kind);
        assertEquals("One", parsed.items.get(0).name);
        assertEquals(0, parsed.hiddenCount);
    }

    @Test
    public void theCopySurvivesANewInstance() throws IOException {
        assertTrue("the first list changes it from nothing", mContinue.refresh(source(BODY, ETAG)));

        UtubotFilmsContinue again = new UtubotFilmsContinue(RuntimeEnvironment.application);
        UtubotFilmsContinue.Parsed stored = again.stored();

        assertEquals(3, stored.items.size());
        assertEquals("tt0112442", stored.items.get(0).titleId);
        assertEquals(42, stored.seq);
        assertEquals(1, stored.hiddenCount);
        assertEquals(ETAG, again.etag());
        assertTrue(again.fetchedAtMs() > 0);

        AtomicReference<String> sent = new AtomicReference<>();
        again.refresh(ifNoneMatch -> {
            sent.set(ifNoneMatch);

            return new UtubotClient.ContinueCache(null, ETAG, true);
        });

        assertEquals("the next request carries the stored ETag", ETAG, sent.get());
    }

    @Test
    public void a304KeepsTheCopyAndOnlyMovesTheTime() throws IOException {
        mContinue.refresh(source(BODY, ETAG));
        long fetchedAt = mContinue.fetchedAtMs();

        assertFalse(mContinue.refresh(ifNoneMatch -> new UtubotClient.ContinueCache(null, ETAG, true)));

        UtubotFilmsContinue again = new UtubotFilmsContinue(RuntimeEnvironment.application);

        assertEquals(3, again.stored().items.size());
        assertEquals(ETAG, again.etag());
        assertTrue(again.fetchedAtMs() >= fetchedAt);
    }

    @Test
    public void theSameListAgainIsNotAChangeAndANewListIs() throws IOException {
        assertTrue(mContinue.refresh(source(BODY, ETAG)));
        assertFalse("the same list again changes nothing", mContinue.refresh(source(BODY, ETAG)));

        String other = BODY.replace("\"name\":\"One\"", "\"name\":\"Two\"");

        assertTrue("a new list changes it", mContinue.refresh(source(other, "\"list-2\"")));
        assertEquals("\"list-2\"", new UtubotFilmsContinue(RuntimeEnvironment.application).etag());
    }

    @Test
    public void aFailedRefreshKeepsTheCopyAndItsTime() throws IOException {
        mContinue.refresh(source(BODY, ETAG));
        long fetchedAt = mContinue.fetchedAtMs();

        try {
            mContinue.refresh(ifNoneMatch -> {
                throw new IOException("The backend could not be reached");
            });
            fail("a failed refresh says so");
        } catch (IOException expected) {
            // the copy and its time stay
        }

        UtubotFilmsContinue again = new UtubotFilmsContinue(RuntimeEnvironment.application);

        assertEquals(3, again.stored().items.size());
        assertEquals(ETAG, again.etag());
        assertEquals(fetchedAt, again.fetchedAtMs());
    }

    @Test
    public void episodeDataInTheServerAnswerFillsTheLocalCache() throws Exception {
        Context context = RuntimeEnvironment.application;
        context.getSharedPreferences("utubot_films_progress", Context.MODE_PRIVATE).edit().clear().commit();
        context.getSharedPreferences("utubot_films_episode_times", Context.MODE_PRIVATE).edit().clear().commit();
        context.getSharedPreferences("utubot_films_episodes", Context.MODE_PRIVATE).edit().clear().commit();
        String body = "{\"seq\":42,\"items\":[{\"title_id\":\"tt0573315\",\"type\":\"series\",\"name\":\"Show\",\"poster\":\"\","
                + "\"kind\":\"next\",\"id\":\"tt0573315:1:13\",\"season\":1,\"episode\":13,\"episode_title\":\"The One\","
                + "\"position_ms\":0,\"duration_ms\":0,\"updated_ms\":1,\"device\":\"Den\",\"reason\":null,"
                + "\"episodes\":[{\"season\":1,\"episode\":12,\"name\":\"Twelve\",\"released_ms\":1},"
                + "{\"season\":1,\"episode\":13,\"name\":\"The One\",\"released_ms\":2}]}],\"hidden\":[]}";

        mContinue.refresh(source(body, ETAG));

        UtubotFilmsProgress progress = new UtubotFilmsProgress(context);
        assertTrue("the episode list came from the server answer, no catalogue fetch", progress.episodesStoredAt("tt0573315") > 0);
        assertEquals("The One", progress.episodeName("tt0573315", 1, 13));
        progress.save("tt0573315:1:12", "series", "tt0573315", "Show", "", 1, 12, 2_700_000, 2_700_000, 1);
        UtubotFilmsProgress.Row row = progress.continueRow(1_000_000_000_000L).get(0);
        assertEquals(UtubotFilmsProgress.RowKind.NEXT, row.kind);
        assertEquals("Next: S01E13 The One", row.subtitle());
    }

    @Test
    public void aTopLevelEpisodeMapInTheServerAnswerFillsTheLocalCache() throws Exception {
        Context context = RuntimeEnvironment.application;
        context.getSharedPreferences("utubot_films_progress", Context.MODE_PRIVATE).edit().clear().commit();
        context.getSharedPreferences("utubot_films_episode_times", Context.MODE_PRIVATE).edit().clear().commit();
        context.getSharedPreferences("utubot_films_episodes", Context.MODE_PRIVATE).edit().clear().commit();
        String body = "{\"seq\":42,\"items\":[{\"title_id\":\"tt0573315\",\"type\":\"series\",\"name\":\"Show\",\"poster\":\"\","
                + "\"kind\":\"finished_unknown\",\"id\":\"tt0573315:2:12\",\"season\":2,\"episode\":12,\"episode_title\":\"\","
                + "\"position_ms\":2700000,\"duration_ms\":2700000,\"updated_ms\":1,\"device\":\"Den\",\"reason\":\"episodes_unknown\"}],"
                + "\"episodes\":{\"tt0573315\":[{\"season\":2,\"episode\":12,\"name\":\"Twelve\",\"released_ms\":1},"
                + "{\"season\":2,\"episode\":13,\"name\":\"Thirteen\",\"released_ms\":2}]},\"hidden\":[]}";

        mContinue.refresh(source(body, ETAG));

        UtubotFilmsProgress progress = new UtubotFilmsProgress(context);
        assertTrue(progress.episodesStoredAt("tt0573315") > 0);
        progress.save("tt0573315:2:12", "series", "tt0573315", "Show", "", 2, 12, 2_700_000, 2_700_000, 1);
        assertEquals("Next: S02E13 Thirteen", progress.continueRow(1_000_000_000_000L).get(0).subtitle());
    }

    @Test
    public void aStoredCopyWithEpisodeDataFillsTheCacheWhenTheRowIsDrawn() {
        Context context = RuntimeEnvironment.application;
        context.getSharedPreferences("utubot_films_progress", Context.MODE_PRIVATE).edit().clear().commit();
        context.getSharedPreferences("utubot_films_episode_times", Context.MODE_PRIVATE).edit().clear().commit();
        context.getSharedPreferences("utubot_films_episodes", Context.MODE_PRIVATE).edit().clear().commit();
        String body = "{\"seq\":42,\"items\":[{\"title_id\":\"tt9\",\"type\":\"series\",\"name\":\"Show\",\"poster\":\"\","
                + "\"kind\":\"next\",\"id\":\"tt9:1:2\",\"season\":1,\"episode\":2,\"episode_title\":\"Two\","
                + "\"position_ms\":0,\"duration_ms\":0,\"updated_ms\":1,\"device\":\"Den\",\"reason\":null,"
                + "\"episodes\":[{\"season\":1,\"episode\":1,\"name\":\"One\",\"released_ms\":1},"
                + "{\"season\":1,\"episode\":2,\"name\":\"Two\",\"released_ms\":2}]}],\"hidden\":[]}";
        context.getSharedPreferences("utubot_films_continue", Context.MODE_PRIVATE).edit()
                .putString("body", body).putLong("fetched_at", System.currentTimeMillis()).commit();

        UtubotFilmsProgress progress = new UtubotFilmsProgress(context);
        UtubotFilmsContinue.load(context).rows(progress);

        assertTrue(progress.episodesStoredAt("tt9") > 0);
    }

    private static List<UtubotFilmsCatalog.Episode> oldEpisodeList() {
        return Arrays.asList(
                new UtubotFilmsCatalog.Episode(1, 1, "First"),
                new UtubotFilmsCatalog.Episode(6, 17, "Seventeen"),
                new UtubotFilmsCatalog.Episode(6, 18, "Eighteen"));
    }

    @Test
    public void anAccidentalShortOldEpisodeKeepsTheNextCardInTheLocalRule() {
        Context context = RuntimeEnvironment.application;
        context.getSharedPreferences("utubot_films_progress", Context.MODE_PRIVATE).edit().clear().commit();
        UtubotFilmsProgress progress = new UtubotFilmsProgress(context);
        progress.rememberEpisodes("tt9", oldEpisodeList());
        progress.save("tt9:6:17", "series", "tt9", "Show", "", 6, 17, 44 * 60_000, 45 * 60_000, 1);
        progress.save("tt9:1:1", "series", "tt9", "Show", "", 1, 1, 44_000, 45 * 60_000, 2);

        UtubotFilmsProgress.Row row = progress.continueRow(1_000_000_000L).get(0);

        assertEquals(UtubotFilmsProgress.RowKind.NEXT, row.kind);
        assertEquals(6, row.season);
        assertEquals(18, row.episode);
        assertEquals("Next: S06E18 Eighteen", row.subtitle());
    }

    @Test
    public void aRewatchedOldEpisodeTakesTheCardAfterSixMinutesInTheLocalRule() {
        Context context = RuntimeEnvironment.application;
        context.getSharedPreferences("utubot_films_progress", Context.MODE_PRIVATE).edit().clear().commit();
        UtubotFilmsProgress progress = new UtubotFilmsProgress(context);
        progress.rememberEpisodes("tt9", oldEpisodeList());
        progress.save("tt9:6:17", "series", "tt9", "Show", "", 6, 17, 44 * 60_000, 45 * 60_000, 1);
        progress.save("tt9:1:1", "series", "tt9", "Show", "", 1, 1, 6 * 60_000, 45 * 60_000, 2);

        UtubotFilmsProgress.Row row = progress.continueRow(1_000_000_000L).get(0);

        assertEquals(UtubotFilmsProgress.RowKind.RESUME, row.kind);
        assertEquals(1, row.season);
        assertEquals(1, row.episode);
        assertEquals("S01E01 - 39 min left", row.subtitle());
    }

    @Test
    public void removingASeriesKeepsTheEpisodePositionAndReopeningResumes() {
        Context context = RuntimeEnvironment.application;
        context.getSharedPreferences("utubot_films_progress", Context.MODE_PRIVATE).edit().clear().commit();
        UtubotFilmsProgress progress = new UtubotFilmsProgress(context);
        progress.rememberEpisodes("tt9", oldEpisodeList());
        progress.save("tt9:6:17", "series", "tt9", "Show", "", 6, 17, 44 * 60_000, 45 * 60_000, 1);
        progress.save("tt9:6:18", "series", "tt9", "Show", "", 6, 18, 15 * 60_000, 45 * 60_000, 2);
        progress.removeFromContinue("tt9", 3);

        assertTrue("the title leaves Continue watching", progress.continueRow(1_000_000_000L).isEmpty());
        UtubotFilmsProgress.Entry episode = progress.get("tt9:6:18");
        assertFalse(episode.removed);
        assertEquals("opening the episode later resumes at its position", 15 * 60_000, episode.resumeMs());

        progress.save("tt9:6:18", "series", "tt9", "Show", "", 6, 18, 16 * 60_000, 45 * 60_000, 4);
        UtubotFilmsProgress.Row row = progress.continueRow(1_000_000_000L).get(0);
        assertEquals(UtubotFilmsProgress.RowKind.RESUME, row.kind);
        assertEquals(6, row.season);
        assertEquals(18, row.episode);
        assertEquals(16 * 60_000, row.entry.positionMs);
    }
}
