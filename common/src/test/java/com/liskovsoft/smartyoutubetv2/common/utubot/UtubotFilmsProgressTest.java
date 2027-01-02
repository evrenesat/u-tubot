package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsProgress.Entry;

import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;
import org.robolectric.shadows.ShadowLog;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashSet;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotFilmsProgressTest {
    private static final long MINUTE = 60_000;
    private static final long NOW = 1_000_000_000L;
    private UtubotFilmsProgress mProgress;

    @Before
    public void setUp() {
        Context context = RuntimeEnvironment.application;
        context.getSharedPreferences("utubot_films_progress", Context.MODE_PRIVATE).edit().clear().commit();
        mProgress = new UtubotFilmsProgress(context);
    }

    @Test
    public void resumesWhereItStoppedAndNeverFromTheFirstSeconds() {
        mProgress.save("tt1", "movie", "tt1", "One", "", 0, 0, 40 * MINUTE, 100 * MINUTE, 1);
        mProgress.save("tt2", "movie", "tt2", "Two", "", 0, 0, 10_000, 100 * MINUTE, 1);

        assertEquals(40 * MINUTE, mProgress.get("tt1").resumeMs());
        assertEquals(0, mProgress.get("tt2").resumeMs());
        assertNull(mProgress.get("tt3"));
    }

    @Test
    public void aShortSaveOverARealPositionKeepsItAndQueuesNothing() {
        mProgress.save("tt1", "movie", "tt1", "One", "", 0, 0, 20 * MINUTE, 100 * MINUTE, 1);
        mProgress.clearPending(Arrays.asList("tt1"), Long.MAX_VALUE);
        mProgress.save("tt1", "movie", "tt1", "One", "", 0, 0, 5_000, 100 * MINUTE, 2);

        assertEquals(20 * MINUTE, mProgress.get("tt1").positionMs);
        assertTrue(mProgress.pending().isEmpty());
    }

    @Test
    public void aShortSaveOverAFinishedRowKeepsItFinished() {
        mProgress.save("tt1", "movie", "tt1", "One", "", 0, 0, 95 * MINUTE, 100 * MINUTE, 1);
        mProgress.clearPending(Arrays.asList("tt1"), Long.MAX_VALUE);
        mProgress.save("tt1", "movie", "tt1", "One", "", 0, 0, 5_000, 100 * MINUTE, 2);

        assertTrue(mProgress.isWatched("tt1"));
    }

    @Test
    public void aFortyFiveSecondSaveOverARealPositionReplacesIt() {
        mProgress.save("tt1", "movie", "tt1", "One", "", 0, 0, 20 * MINUTE, 100 * MINUTE, 1);
        mProgress.save("tt1", "movie", "tt1", "One", "", 0, 0, 45_000, 100 * MINUTE, 2);

        assertEquals(45_000, mProgress.get("tt1").positionMs);
    }

    @Test
    public void timeLeftIsInWholeMinutesThenHours() {
        mProgress.save("tt1", "movie", "tt1", "One", "", 0, 0, 60 * MINUTE, 100 * MINUTE, 1);
        mProgress.save("tt2", "movie", "tt2", "Two", "", 0, 0, 35 * MINUTE, 100 * MINUTE, 1);

        assertEquals("40 min left", mProgress.get("tt1").timeLeft());
        assertEquals("1 h 5 min left", mProgress.get("tt2").timeLeft());
        assertEquals("2 h left", UtubotFilmsProgress.timeLeft(120 * MINUTE));
        assertEquals("1 min left", UtubotFilmsProgress.timeLeft(1_000));
        assertEquals("", UtubotFilmsProgress.timeLeft(0));
    }

    @Test
    public void aTitleNearTheEndIsWatchedAndLeavesTheContinueRow() {
        mProgress.save("tt1", "movie", "tt1", "One", "", 0, 0, 95 * MINUTE, 100 * MINUTE, 1);
        mProgress.save("tt2", "movie", "tt2", "Two", "", 0, 0, 20 * MINUTE, 100 * MINUTE, 2);

        assertTrue(mProgress.isWatched("tt1"));
        assertFalse(mProgress.isWatched("tt2"));
        assertEquals(0, mProgress.get("tt1").resumeMs());

        List<UtubotFilmsProgress.Row> row = mProgress.continueRow(NOW);

        assertEquals(1, row.size());
        assertEquals("tt2", row.get(0).titleId);
    }

    @Test
    public void aSeriesShowsOnlyItsLatestEpisodeNewestFirst() {
        mProgress.save("tt9:1:1", "series", "tt9", "Show", "", 1, 1, 20 * MINUTE, 45 * MINUTE, 1);
        mProgress.save("tt9:1:2", "series", "tt9", "Show", "", 1, 2, 10 * MINUTE, 45 * MINUTE, 3);
        mProgress.save("tt1", "movie", "tt1", "One", "", 0, 0, 20 * MINUTE, 100 * MINUTE, 2);

        List<UtubotFilmsProgress.Row> row = mProgress.continueRow(NOW);

        assertEquals(2, row.size());
        assertEquals(2, row.get(0).episode);
        assertEquals("tt1", row.get(1).titleId);
    }

    private static List<UtubotFilmsCatalog.Episode> episodes() {
        return Arrays.asList(
                new UtubotFilmsCatalog.Episode(1, 1, "Premiere"),
                new UtubotFilmsCatalog.Episode(1, 2, "Episode 2: Back and Back"),
                new UtubotFilmsCatalog.Episode(2, 1, "Mind the Baby"),
                new UtubotFilmsCatalog.Episode(2, 2, "Not aired yet", NOW + 1_000_000));
    }

    private void finish(int season, int episode, long at) {
        mProgress.save("tt9:" + season + ":" + episode, "series", "tt9", "Show", "", season, episode, 44 * MINUTE, 45 * MINUTE, at);
    }

    @Test
    public void aFinishedEpisodeKeepsTheSeriesWithTheNextEpisode() {
        mProgress.rememberEpisodes("tt9", episodes());
        finish(1, 1, 1);

        List<UtubotFilmsProgress.Row> row = mProgress.continueRow(NOW);

        assertEquals(1, row.size());
        assertEquals(UtubotFilmsProgress.RowKind.NEXT, row.get(0).kind);
        assertEquals(1, row.get(0).season);
        assertEquals(2, row.get(0).episode);
        assertEquals("Next: S01E02 Back and Back", row.get(0).subtitle());
        assertEquals(0f, row.get(0).share(), 0f);
    }

    @Test
    public void theNextEpisodeCrossesIntoTheNextSeason() {
        mProgress.rememberEpisodes("tt9", episodes());
        finish(1, 2, 1);

        UtubotFilmsProgress.Row row = mProgress.continueRow(NOW).get(0);

        assertEquals(2, row.season);
        assertEquals(1, row.episode);
    }

    @Test
    public void theSeriesLeavesAfterItsLastAiredEpisode() {
        mProgress.rememberEpisodes("tt9", episodes());
        finish(2, 1, 1);

        assertTrue(mProgress.continueRow(NOW).isEmpty());
    }

    @Test
    public void anUnfinishedEpisodeIsResumedNotSkipped() {
        mProgress.rememberEpisodes("tt9", episodes());
        finish(1, 1, 1);
        mProgress.save("tt9:1:2", "series", "tt9", "Show", "", 1, 2, 10 * MINUTE, 45 * MINUTE, 2);

        UtubotFilmsProgress.Row row = mProgress.continueRow(NOW).get(0);

        assertEquals(UtubotFilmsProgress.RowKind.RESUME, row.kind);
        assertEquals(2, row.episode);
        assertEquals("S01E02 - 35 min left", row.subtitle());
    }

    @Test
    public void aRemovedSeriesStaysOutUntilWatchedAgain() {
        mProgress.rememberEpisodes("tt9", episodes());
        finish(1, 1, 10);
        mProgress.removeFromContinue("tt9", 20);

        assertTrue(mProgress.continueRow(NOW).isEmpty());

        finish(1, 2, 30);

        assertEquals(1, mProgress.continueRow(NOW).size());
        assertEquals(2, mProgress.continueRow(NOW).get(0).season);
    }

    @Test
    public void removingASeriesKeepsItsFinishedEpisodesWatched() {
        mProgress.rememberEpisodes("tt9", episodes());
        finish(1, 1, 10);
        mProgress.save("tt9:1:2", "series", "tt9", "Show", "", 1, 2, 10 * MINUTE, 45 * MINUTE, 11);
        mProgress.removeFromContinue("tt9", 20);

        assertTrue("a finished episode keeps its mark", mProgress.isWatched("tt9:1:1"));
        assertFalse(mProgress.get("tt9:1:1").removed);
        assertFalse("the unfinished episode keeps its position", mProgress.get("tt9:1:2").removed);
        assertEquals(10 * MINUTE, mProgress.get("tt9:1:2").positionMs);
        assertEquals(10 * MINUTE, mProgress.get("tt9:1:2").resumeMs());
        assertTrue(mProgress.get("tt9").removed);
        assertEquals(20, mProgress.get("tt9").updatedAt);
        assertTrue(mProgress.continueRow(NOW).isEmpty());
    }

    @Test
    public void aSeriesWithANextCardIsHiddenByTheDismissalAndReturnsAfterNewProgress() {
        mProgress.rememberEpisodes("tt9", episodes());
        finish(1, 1, 10);
        assertEquals(1, mProgress.continueRow(NOW).size());

        mProgress.removeFromContinue("tt9", 20);
        assertTrue(mProgress.continueRow(NOW).isEmpty());

        mProgress.save("tt9:1:2", "series", "tt9", "Show", "", 1, 2, 5 * MINUTE, 45 * MINUTE, 30);

        List<UtubotFilmsProgress.Row> row = mProgress.continueRow(NOW);
        assertEquals(1, row.size());
        assertEquals(UtubotFilmsProgress.RowKind.RESUME, row.get(0).kind);
        assertEquals(2, row.get(0).episode);
    }

    @Test
    public void newProgressOnAnyEpisodeBringsTheSeriesBack() {
        mProgress.rememberEpisodes("tt9", episodes());
        finish(1, 1, 10);
        mProgress.removeFromContinue("tt9", 20);

        finish(1, 1, 25);

        List<UtubotFilmsProgress.Row> row = mProgress.continueRow(NOW);
        assertEquals(1, row.size());
        assertEquals(UtubotFilmsProgress.RowKind.NEXT, row.get(0).kind);
        assertTrue(mProgress.isWatched("tt9:1:1"));
    }

    @Test
    public void aFilmMarkedWatchedKeepsItsMarkWhenRemoved() {
        mProgress.markWatched("tt1", "movie", "One", "", 10);
        mProgress.removeFromContinue("tt1", 20);

        assertTrue(mProgress.isWatched("tt1"));
        assertFalse(mProgress.get("tt1").removed);
        assertTrue(mProgress.continueRow(NOW).isEmpty());
    }

    @Test
    public void aFinishedFilmLeavesTheRowAndNeverComesBackAsNext() {
        mProgress.save("tt1", "movie", "tt1", "One", "", 0, 0, 99 * MINUTE, 100 * MINUTE, 1);

        assertTrue(mProgress.continueRow(NOW).isEmpty());
    }

    @Test
    public void withoutAnEpisodeListAFinishedEpisodeStaysWithAFinishedCard() {
        finish(1, 1, 1);

        List<UtubotFilmsProgress.Row> row = mProgress.continueRow(NOW);

        assertEquals(1, row.size());
        assertEquals(UtubotFilmsProgress.RowKind.FINISHED_UNKNOWN, row.get(0).kind);
        assertEquals("S01E01 finished", row.get(0).subtitle());
    }

    @Test
    public void aStremioRowIsHiddenWhenTheTitleWasRemovedAfterItsLastWatch() {
        Context context = RuntimeEnvironment.application;
        context.getSharedPreferences("utubot_films_watchlist", Context.MODE_PRIVATE).edit().clear().commit();
        UtubotFilmsWatchlist watchlist = new UtubotFilmsWatchlist(context);
        UtubotStremioClient.ImportedItem gone = new UtubotStremioClient.ImportedItem("tt1", "movie", "tt1", "One", "", 0, 0, 20 * MINUTE,
                false, 100, 90 * MINUTE, 1);
        UtubotStremioClient.ImportedItem kept = new UtubotStremioClient.ImportedItem("tt2", "movie", "tt2", "Two", "", 0, 0, 20 * MINUTE,
                false, 100, 90 * MINUTE, 1);
        watchlist.apply(new UtubotStremioClient.ImportResult(2, 2, 0, 0, Arrays.asList(gone, kept),
                Arrays.asList(gone, kept), true));
        mProgress.removeFromContinue("tt1", 200);

        List<UtubotFilmsBrowse.RowData> rows = UtubotFilmsBrowse.libraryRows(mProgress, watchlist, NOW);

        assertEquals("a removal newer than the Stremio entry hides it", 1, rows.get(0).cards.size());
        assertEquals("tt2", rows.get(0).cards.get(0).filmCard.id);
    }

    @Test
    public void aStremioRowNewerThanTheRemovalShowsAgain() {
        Context context = RuntimeEnvironment.application;
        context.getSharedPreferences("utubot_films_watchlist", Context.MODE_PRIVATE).edit().clear().commit();
        UtubotFilmsWatchlist watchlist = new UtubotFilmsWatchlist(context);
        UtubotStremioClient.ImportedItem one = new UtubotStremioClient.ImportedItem("tt1", "movie", "tt1", "One", "", 0, 0, 20 * MINUTE,
                false, 500, 90 * MINUTE, 1);
        watchlist.apply(new UtubotStremioClient.ImportResult(1, 1, 0, 0, Arrays.asList(one), Arrays.asList(one), true));
        mProgress.removeFromContinue("tt1", 200);

        assertEquals(1, UtubotFilmsBrowse.libraryRows(mProgress, watchlist, NOW).get(0).cards.size());
    }

    @Test
    public void episodesArrivingLaterTurnTheFinishedCardIntoTheNextCard() {
        finish(1, 1, 1);
        assertEquals("S01E01 finished", mProgress.continueRow(NOW).get(0).subtitle());

        mProgress.rememberEpisodes("tt9", episodes(), NOW);
        UtubotFilmsProgress.Row row = mProgress.continueRow(NOW).get(0);

        assertEquals(UtubotFilmsProgress.RowKind.NEXT, row.kind);
        assertEquals("Next: S01E02 Back and Back", row.subtitle());
    }

    @Test
    public void aSeriesWithALaterEpisodeOfUnknownAirDateKeepsTheNextCard() {
        mProgress.rememberEpisodes("tt9", Arrays.asList(new UtubotFilmsCatalog.Episode(1, 1, "A"), new UtubotFilmsCatalog.Episode(1, 2, "B")), NOW);
        finish(1, 1, 1);

        UtubotFilmsProgress.Row row = mProgress.continueRow(NOW).get(0);

        assertEquals(UtubotFilmsProgress.RowKind.NEXT, row.kind);
        assertEquals(2, row.episode);
    }

    @Test
    public void aRemovedSeriesWithoutAListStaysOutOfTheRow() {
        finish(1, 1, 1);
        mProgress.removeFromContinue("tt9", 5);

        assertTrue(mProgress.continueRow(NOW).isEmpty());
    }

    @Test
    public void aSeriesWithoutAListIsDueForAFetch() {
        finish(1, 1, 1);

        assertEquals(Arrays.asList("tt9"), mProgress.seriesNeedingEpisodes(NOW));
    }

    @Test
    public void aFreshListIsNotDueAndAStaleOneIs() {
        finish(1, 1, 1);
        mProgress.rememberEpisodes("tt9", episodes(), NOW);

        assertTrue(mProgress.seriesNeedingEpisodes(NOW + UtubotFilmsProgress.EPISODES_FRESH_MS - 1).isEmpty());
        assertEquals(Arrays.asList("tt9"), mProgress.seriesNeedingEpisodes(NOW + UtubotFilmsProgress.EPISODES_FRESH_MS));
    }

    @Test
    public void aSeriesStillInProgressIsNotDueForAFetch() {
        mProgress.save("tt9:1:1", "series", "tt9", "Show", "", 1, 1, 20 * MINUTE, 45 * MINUTE, 1);

        assertTrue(mProgress.seriesNeedingEpisodes(NOW).isEmpty());
    }

    @Test
    public void aSeriesRemovedFromTheRowIsNotDueForAFetch() {
        finish(1, 1, 1);
        mProgress.removeFromContinue("tt9", 5);

        assertTrue(mProgress.seriesNeedingEpisodes(NOW).isEmpty());
    }

    @Test
    public void anEpisodeRequestIsRateLimitedPerTitle() {
        assertTrue(mProgress.claimEpisodeRequest("tt9", NOW));
        assertFalse(mProgress.claimEpisodeRequest("tt9", NOW + UtubotFilmsProgress.EPISODE_REQUEST_GAP_MS - 1));
        assertTrue(mProgress.claimEpisodeRequest("tt9", NOW + UtubotFilmsProgress.EPISODE_REQUEST_GAP_MS));
        assertTrue(mProgress.claimEpisodeRequest("tt10", NOW));
    }

    @Test
    public void theContinueRowLogsOneLinePerFinishedSeries() {
        ShadowLog.reset();
        finish(1, 1, 1);
        mProgress.continueRow(NOW);

        assertEquals("continue: tt9 \"Show\" shown kind=finished_unknown anchor=S01E01 episodes=0 next=unknown source=local", lastLog());

        mProgress.rememberEpisodes("tt9", episodes(), NOW);
        mProgress.continueRow(NOW);

        assertEquals("continue: tt9 \"Show\" shown kind=next anchor=S01E01 episodes=4 next=S01E02 source=local", lastLog());

        finish(2, 1, 2);
        mProgress.continueRow(NOW);

        assertEquals("continue: tt9 \"Show\" hidden reason=waiting_for_air_date anchor=S02E01 episodes=4 next=none source=local", lastLog());
    }

    @Test
    public void everyTitleConsideredLogsItsReasonIncludingHiddenOnes() {
        ShadowLog.reset();
        mProgress.save("tt5:1:1", "series", "tt5", "Early", "", 1, 1, 10_000, 45 * MINUTE, 1);
        mProgress.save("tt6", "movie", "tt6", "Gone", "", 0, 0, 20 * MINUTE, 100 * MINUTE, 2);
        mProgress.removeFromContinue("tt6", 3);
        mProgress.save("tt7", "movie", "tt7", "Shown", "", 0, 0, 20 * MINUTE, 100 * MINUTE, 4);

        assertEquals(1, mProgress.continueRow(NOW).size());

        List<String> lines = logs();

        assertEquals(3, lines.size());
        assertTrue(lines.contains("continue: tt5 \"Early\" hidden reason=below_floor anchor=none episodes=0 source=local"));
        assertTrue(lines.contains("continue: tt6 \"Gone\" hidden reason=dismissed anchor=none episodes=0 source=local"));
        assertTrue(lines.contains("continue: tt7 \"Shown\" shown kind=resume anchor=film episodes=0 source=local"));
    }

    @Test
    public void aStartUnderTheFloorNeverHidesAnOlderFinishedSeries() {
        List<UtubotFilmsCatalog.Episode> list = Arrays.asList(new UtubotFilmsCatalog.Episode(1, 12, "Twelve"),
                new UtubotFilmsCatalog.Episode(1, 13, "Thirteen"));
        mProgress.rememberEpisodes("tt9", list, NOW);
        finish(1, 12, 1);
        mProgress.save("tt9:1:13", "series", "tt9", "Show", "", 1, 13, 10_000, 45 * MINUTE, 2);

        List<UtubotFilmsProgress.Row> row = mProgress.continueRow(NOW);

        assertEquals(1, row.size());
        assertEquals(UtubotFilmsProgress.RowKind.NEXT, row.get(0).kind);
        assertEquals("Next: S01E13 Thirteen", row.get(0).subtitle());
    }

    @Test
    public void aStartUnderTheFloorWithoutAListKeepsTheFinishedCard() {
        finish(1, 12, 1);
        mProgress.save("tt9:1:13", "series", "tt9", "Show", "", 1, 13, 10_000, 45 * MINUTE, 2);

        List<UtubotFilmsProgress.Row> row = mProgress.continueRow(NOW);

        assertEquals(1, row.size());
        assertEquals("S01E12 finished", row.get(0).subtitle());
    }

    @Test
    public void aStartUnderTheFloorDoesNotBringARemovedSeriesBack() {
        finish(1, 12, 1);
        mProgress.removeFromContinue("tt9", 2);
        mProgress.save("tt9:1:13", "series", "tt9", "Show", "", 1, 13, 10_000, 45 * MINUTE, 3);

        assertTrue(mProgress.continueRow(NOW).isEmpty());
        assertTrue(mProgress.seriesNeedingEpisodes(NOW).isEmpty());
    }

    @Test
    public void theNextEpisodeSkipsEpisodesAlreadyFinished() {
        List<UtubotFilmsCatalog.Episode> list = new ArrayList<>();

        for (int number = 1; number <= 10; number++) {
            list.add(new UtubotFilmsCatalog.Episode(1, number, "Title " + number));
        }

        mProgress.rememberEpisodes("tt9", list, NOW);
        finish(1, 6, 1);
        finish(1, 8, 2);
        finish(1, 9, 3);
        finish(1, 5, 4);

        UtubotFilmsProgress.Row row = mProgress.continueRow(NOW).get(0);

        assertEquals(UtubotFilmsProgress.RowKind.NEXT, row.kind);
        assertEquals("Next: S01E07 Title 7", row.subtitle());
    }

    @Test
    public void aWatchedIdFromTheServerFinishesAFilmAndSkipsASeriesEpisode() {
        mProgress.rememberEpisodes("tt9", episodes(), NOW);
        mProgress.save("tt9:1:1", "series", "tt9", "Show", "", 1, 1, 10 * MINUTE, 45 * MINUTE, 1);
        mProgress.save("tt1", "movie", "tt1", "One", "", 0, 0, 20 * MINUTE, 100 * MINUTE, 2);

        List<UtubotFilmsProgress.Row> rows = mProgress.continueRow(NOW,
                new HashSet<>(Arrays.asList("tt9:1:1", "tt1")));

        assertEquals("the watched episode finishes and the series goes on to its next episode",
                UtubotFilmsProgress.RowKind.NEXT, rows.get(0).kind);
        assertEquals("Next: S01E02 Back and Back", rows.get(0).subtitle());
        assertEquals("the watched film leaves the row", 1, rows.size());
    }

    @Test
    public void aTitleUnderTheFloorAloneIsNotAnAnchor() {
        mProgress.save("tt9:1:1", "series", "tt9", "Show", "", 1, 1, 10_000, 45 * MINUTE, 1);

        assertTrue(mProgress.continueRow(NOW).isEmpty());
        assertTrue(mProgress.seriesNeedingEpisodes(NOW).isEmpty());
    }

    @Test
    public void anAccidentalShortSpecialEarlierThanTheEpisodeDoesNotTakeOver() {
        mProgress.rememberEpisodes("tt9", episodes(), NOW);
        finish(1, 1, 1);
        mProgress.save("tt9:0:1", "series", "tt9", "Show", "", 0, 1, 44_000, 45 * MINUTE, 2);

        UtubotFilmsProgress.Row row = mProgress.continueRow(NOW).get(0);

        assertEquals(UtubotFilmsProgress.RowKind.NEXT, row.kind);
        assertEquals("Next: S01E02 Back and Back", row.subtitle());
    }

    @Test
    public void aRemovalAtTheSameMillisecondAsTheEpisodeSaveHidesTheTitle() {
        mProgress.rememberEpisodes("tt9", episodes(), NOW);
        mProgress.save("tt9:6:18", "series", "tt9", "Show", "", 6, 18, 15 * MINUTE, 45 * MINUTE, 50);
        mProgress.removeFromContinue("tt9", 50);

        assertTrue("a removal dated at the episode's own time hides the title", mProgress.continueRow(NOW).isEmpty());
        assertFalse("the episode keeps its position", mProgress.get("tt9:6:18").removed);
    }

    @Test
    public void aSeriesDismissalAtTheEpisodeTimeAlsoStopsTheEpisodeFetch() {
        mProgress.rememberEpisodes("tt9", episodes(), NOW);
        mProgress.save("tt9:6:18", "series", "tt9", "Show", "", 6, 18, 15 * MINUTE, 45 * MINUTE, 50);
        mProgress.removeFromContinue("tt9", 50);

        assertTrue(mProgress.seriesNeedingEpisodes(NOW).isEmpty());
    }

    private static List<String> logs() {
        List<String> lines = new ArrayList<>();

        for (ShadowLog.LogItem item : ShadowLog.getLogsForTag("UtubotFilms")) {
            lines.add(item.msg);
        }

        return lines;
    }

    private static String lastLog() {
        List<ShadowLog.LogItem> logs = ShadowLog.getLogsForTag("UtubotFilms");

        return logs.get(logs.size() - 1).msg;
    }
}
