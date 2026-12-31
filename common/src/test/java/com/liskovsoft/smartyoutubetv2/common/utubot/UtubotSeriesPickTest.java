package com.liskovsoft.smartyoutubetv2.common.utubot;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsCatalog.Episode;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsProgress.Entry;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotSeriesPick.Known;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotSeriesPick.Pick;

import org.junit.Test;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;

/**
 * The one rule for which episode a series opens on: the card's episode, the newest started or finished row, the marks, then the first
 * aired episode. A finished anchor opens the first aired, unfinished episode after it, and stays itself when none follows.
 */
public class UtubotSeriesPickTest {
    private static final long NOW = 1_000_000L;
    private static final String SERIES = "tt1000001";
    private static final long MINUTE = 60_000L;

    private static List<Episode> episodes() {
        List<Episode> list = new ArrayList<>();
        for (int number = 1; number <= 3; number++) {
            list.add(new Episode(1, number, "Episode " + number));
        }
        list.add(new Episode(2, 1, "Episode 1"));
        list.add(new Episode(2, 2, "Episode 2"));
        return list;
    }

    private static Entry makeRow(int season, int episode, long positionMs, long durationMs, long updatedAt) {
        return new Entry(SERIES + ":" + season + ":" + episode, "series", SERIES, "Show", "", season, episode, positionMs, durationMs,
                updatedAt, "", false, 0);
    }

    private static final class FakeKnown implements Known {
        private final Map<String, Entry> mEntries = new HashMap<>();
        private final Set<String> mMarked = new HashSet<>();

        FakeKnown row(int season, int episode, long positionMs, long durationMs, long updatedAt) {
            mEntries.put(season + ":" + episode, makeRow(season, episode, positionMs, durationMs, updatedAt));

            return this;
        }

        FakeKnown mark(int season, int episode) {
            mMarked.add(season + ":" + episode);

            return this;
        }

        @Override
        public Entry entry(Episode episode) {
            return mEntries.get(episode.season + ":" + episode.number);
        }

        @Override
        public boolean marked(Episode episode) {
            return mMarked.contains(episode.season + ":" + episode.number);
        }
    }

    private static Pick pick(List<Episode> episodes, int season, int episode, FakeKnown known) {
        return new UtubotSeriesPick(episodes, season, episode, known, NOW).pick();
    }

    private static Episode pickInSeason(List<Episode> episodes, int season, FakeKnown known) {
        return new UtubotSeriesPick(episodes, 0, 0, known, NOW).pickInSeason(season);
    }

    @Test
    public void theCardEpisodePresentIsChosenAsItIs() {
        Pick pick = pick(episodes(), 2, 1, new FakeKnown());

        assertNotNull(pick);
        assertEquals(2, pick.episode.season);
        assertEquals(1, pick.episode.number);
        assertEquals("card", pick.reason);
    }

    @Test
    public void aCardEpisodeNotInTheListFallsToWhatIsKnown() {
        FakeKnown known = new FakeKnown().mark(1, 2);

        Pick pick = pick(episodes(), 9, 9, known);

        assertEquals(1, pick.episode.season);
        assertEquals(3, pick.episode.number);
        assertEquals("after_marks", pick.reason);
    }

    @Test
    public void aFinishedCardEpisodeGivesTheNextAiredUnfinishedOne() {
        FakeKnown byMark = new FakeKnown().mark(1, 2);
        Pick marked = pick(episodes(), 1, 2, byMark);

        assertEquals(1, marked.episode.season);
        assertEquals(3, marked.episode.number);
        assertEquals("card_finished_next", marked.reason);

        FakeKnown byRow = new FakeKnown().row(1, 2, MINUTE, MINUTE, 10);
        Pick row = pick(episodes(), 1, 2, byRow);

        assertEquals(3, row.episode.number);
        assertEquals("card_finished_next", row.reason);
    }

    @Test
    public void theNewestStartedRowGivesThatEpisode() {
        FakeKnown known = new FakeKnown()
                .row(1, 1, MINUTE, MINUTE, 100)
                .row(1, 2, 30_000, MINUTE, 200);

        Pick pick = pick(episodes(), 0, 0, known);

        assertEquals(1, pick.episode.season);
        assertEquals(2, pick.episode.number);
        assertEquals("resume", pick.reason);
    }

    @Test
    public void aFinishedRowAtTheLastEpisodeOfASeasonGivesTheNextSeasonsFirstEpisode() {
        FakeKnown known = new FakeKnown().row(1, 3, MINUTE, MINUTE, 100);

        Pick pick = pick(episodes(), 0, 0, known);

        assertEquals(2, pick.episode.season);
        assertEquals(1, pick.episode.number);
        assertEquals("next", pick.reason);
    }

    @Test
    public void whenTheNextEpisodeHasNotAiredTheFinishedAnchorStays() {
        List<Episode> episodes = new ArrayList<>(Arrays.asList(
                new Episode(1, 1, "Episode 1"),
                new Episode(1, 2, "Episode 2"),
                new Episode(1, 3, "Episode 3", NOW + 1000)));
        FakeKnown known = new FakeKnown().row(1, 2, MINUTE, MINUTE, 100);

        Pick pick = pick(episodes, 0, 0, known);

        assertEquals(1, pick.episode.season);
        assertEquals(2, pick.episode.number);
        assertEquals("finished_last", pick.reason);
    }

    @Test
    public void marksOnlyOpenAfterTheLastMarkedEpisode() {
        FakeKnown known = new FakeKnown().mark(1, 1).mark(1, 2);

        Pick pick = pick(episodes(), 0, 0, known);

        assertEquals(1, pick.episode.season);
        assertEquals(3, pick.episode.number);
        assertEquals("after_marks", pick.reason);
    }

    @Test
    public void rowsOlderThanMarksDoNotDecideTheEpisode() {
        FakeKnown underFloor = new FakeKnown().row(1, 1, 10_000, MINUTE, 500).mark(1, 2);
        Pick pick = pick(episodes(), 0, 0, underFloor);

        assertEquals(1, pick.episode.season);
        assertEquals(3, pick.episode.number);
        assertEquals("after_marks", pick.reason);

        FakeKnown finishedRow = new FakeKnown().row(1, 1, MINUTE, MINUTE, 500).mark(1, 2);
        Pick afterFinished = pick(episodes(), 0, 0, finishedRow);

        assertEquals(3, afterFinished.episode.number);
        assertEquals("next", afterFinished.reason);
    }

    @Test
    public void nothingKnownOpensTheFirstAiredEpisode() {
        Pick pick = pick(episodes(), 0, 0, new FakeKnown());

        assertEquals(1, pick.episode.season);
        assertEquals(1, pick.episode.number);
        assertEquals("first", pick.reason);

        List<Episode> later = new ArrayList<>(Arrays.asList(
                new Episode(1, 1, "Episode 1", NOW + 1000),
                new Episode(1, 2, "Episode 2")));
        Pick aired = pick(later, 0, 0, new FakeKnown());

        assertEquals(1, aired.episode.season);
        assertEquals(2, aired.episode.number);
        assertEquals("first", aired.reason);
    }

    @Test
    public void everyEpisodeFinishedStaysOnTheLastFinishedAnchor() {
        FakeKnown known = new FakeKnown()
                .mark(1, 1).mark(1, 2).mark(1, 3).mark(2, 1).mark(2, 2);

        Pick pick = pick(episodes(), 0, 0, known);

        assertEquals(2, pick.episode.season);
        assertEquals(2, pick.episode.number);
        assertEquals("finished_last", pick.reason);
    }

    @Test
    public void anEmptyListGivesNull() {
        assertNull(new UtubotSeriesPick(Collections.emptyList(), 0, 0, new FakeKnown(), NOW).pick());
        assertNull(new UtubotSeriesPick(Collections.emptyList(), 0, 0, new FakeKnown(), NOW).pickInSeason(1));
    }

    @Test
    public void pickInSeasonInProgressGivesTheNewestStartedEpisodeOfThatSeason() {
        FakeKnown known = new FakeKnown()
                .row(2, 1, 30_000, MINUTE, 100)
                .row(2, 2, 30_000, MINUTE, 200);

        Episode episode = pickInSeason(episodes(), 2, known);

        assertEquals(2, episode.season);
        assertEquals(2, episode.number);
    }

    @Test
    public void pickInSeasonAfterFinishedGivesTheFirstUnfinishedEpisodeAfterTheLastFinishedOne() {
        FakeKnown known = new FakeKnown().mark(1, 2);

        Episode episode = pickInSeason(episodes(), 1, known);

        assertEquals(1, episode.season);
        assertEquals(3, episode.number);
    }

    @Test
    public void pickInSeasonFinishedGivesItsFirstEpisode() {
        FakeKnown known = new FakeKnown().mark(2, 1).mark(2, 2);

        Episode episode = pickInSeason(episodes(), 2, known);

        assertEquals(2, episode.season);
        assertEquals(1, episode.number);
    }

    @Test
    public void pickInSeasonUntouchedGivesItsFirstEpisode() {
        Episode episode = pickInSeason(episodes(), 2, new FakeKnown());

        assertEquals(2, episode.season);
        assertEquals(1, episode.number);
    }
}
