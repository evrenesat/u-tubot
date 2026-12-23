package com.liskovsoft.smartyoutubetv2.common.utubot;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotGlobalSearch.Board;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotGlobalSearch.Chip;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotGlobalSearch.Kind;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotGlobalSearch.Source;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotGlobalSearch.State;

import org.junit.Test;

import java.util.Arrays;
import java.util.Collections;
import java.util.EnumSet;

/** The rules of the one search (#392): the order of the rows by entry, what a chip keeps, where a late row lands, which row a result is for */
public class UtubotGlobalSearchTest {
    private static final EnumSet<Source> BOTH = EnumSet.of(Source.STREMIO, Source.YOUTUBE);

    @Test
    public void aSearchFromFilmsStartsWithTheFilmRowsAndFromAnywhereElseWithYouTube() {
        assertEquals(Arrays.asList(Kind.FILMS, Kind.SERIES, Kind.VIDEOS, Kind.SHORT_VIDEOS, Kind.SHORTS, Kind.PLAYLISTS, Kind.CHANNELS),
                UtubotGlobalSearch.order(UtubotSearchRoute.Target.FILMS, false));
        assertEquals(Arrays.asList(Kind.VIDEOS, Kind.SHORT_VIDEOS, Kind.SHORTS, Kind.PLAYLISTS, Kind.CHANNELS, Kind.FILMS, Kind.SERIES),
                UtubotGlobalSearch.order(UtubotSearchRoute.Target.YOUTUBE, false));
    }

    @Test
    public void theSeriesStandAboveTheFilmsWhenTheAddOnRanksThemHigher() {
        assertEquals(Arrays.asList(Kind.SERIES, Kind.FILMS), UtubotGlobalSearch.order(UtubotSearchRoute.Target.FILMS, true).subList(0, 2));
        assertEquals(Arrays.asList(Kind.SERIES, Kind.FILMS), UtubotGlobalSearch.order(UtubotSearchRoute.Target.YOUTUBE, true).subList(5, 7));
    }

    @Test
    public void everyResultOfYouTubeBelongsToOneRow() {
        assertEquals(Kind.CHANNELS, UtubotGlobalSearch.classify(true, false, false, 0));
        assertEquals(Kind.PLAYLISTS, UtubotGlobalSearch.classify(false, true, false, 0));
        assertEquals(Kind.SHORTS, UtubotGlobalSearch.classify(false, false, true, 30_000));
        assertEquals(Kind.SHORT_VIDEOS, UtubotGlobalSearch.classify(false, false, false, UtubotGlobalSearch.SHORT_VIDEO_MAX_MS));
        assertEquals(Kind.VIDEOS, UtubotGlobalSearch.classify(false, false, false, UtubotGlobalSearch.SHORT_VIDEO_MAX_MS + 1));
        assertEquals("a live stream or a video of unknown length is a video", Kind.VIDEOS, UtubotGlobalSearch.classify(false, false, false, -1));
    }

    @Test
    public void aChipKeepsOnlyItsKinds() {
        for (Kind kind : Kind.values()) {
            assertTrue(Chip.ALL.includes(kind));
        }

        assertTrue(Chip.FILMS.includes(Kind.FILMS));
        assertFalse(Chip.FILMS.includes(Kind.SERIES));
        assertTrue(Chip.YOUTUBE.includes(Kind.CHANNELS));
        assertFalse(Chip.YOUTUBE.includes(Kind.FILMS));
        assertTrue(Chip.SHORTS.includes(Kind.SHORTS) && Chip.SHORTS.includes(Kind.SHORT_VIDEOS));
        assertFalse(Chip.SHORTS.includes(Kind.VIDEOS));
        assertEquals(Chip.PLAYLISTS, Chip.moreOf(Kind.PLAYLISTS));
        assertEquals(Chip.YOUTUBE, Chip.moreOf(Kind.VIDEOS));
    }

    @Test
    public void allShowsAFewCardsAndAChipShowsEverything() {
        assertEquals(UtubotGlobalSearch.ALL_ROW_LIMIT, UtubotGlobalSearch.limit(Chip.ALL));
        assertEquals(Integer.MAX_VALUE, UtubotGlobalSearch.limit(Chip.PLAYLISTS));
    }

    @Test
    public void everyRowIsThereFromTheStartAndALateRowLandsBetweenTheOthers() {
        Board board = new Board(UtubotSearchRoute.Target.YOUTUBE, Chip.ALL, BOTH);

        assertEquals(Arrays.asList(Kind.VIDEOS, Kind.SHORT_VIDEOS, Kind.SHORTS, Kind.PLAYLISTS, Kind.CHANNELS, Kind.FILMS, Kind.SERIES), board.shown());

        // The shorts and the playlists have nothing: their rows go and the others move up
        board.set(Kind.SHORTS, State.EMPTY);
        board.set(Kind.PLAYLISTS, State.EMPTY);
        assertEquals(Arrays.asList(Kind.VIDEOS, Kind.SHORT_VIDEOS, Kind.CHANNELS, Kind.FILMS, Kind.SERIES), board.shown());
        assertEquals(2, board.positionOf(Kind.CHANNELS));

        // A row that comes back later (a next page held a playlist) lands before the channels, not at the end
        board.set(Kind.PLAYLISTS, State.READY);
        assertEquals(2, board.positionOf(Kind.PLAYLISTS));
        assertEquals(3, board.positionOf(Kind.CHANNELS));
    }

    @Test
    public void aSourceThatDoesNotExistHasNoRows() {
        Board board = new Board(UtubotSearchRoute.Target.YOUTUBE, Chip.ALL, EnumSet.of(Source.YOUTUBE));

        assertEquals(Arrays.asList(Kind.VIDEOS, Kind.SHORT_VIDEOS, Kind.SHORTS, Kind.PLAYLISTS, Kind.CHANNELS), board.shown());
    }

    @Test
    public void aChipNarrowsTheRowsOnScreenAndKeepsTheOrder() {
        Board board = new Board(UtubotSearchRoute.Target.FILMS, Chip.ALL, BOTH);

        board.setChip(Chip.YOUTUBE);
        assertEquals(Arrays.asList(Kind.VIDEOS, Kind.SHORT_VIDEOS, Kind.SHORTS, Kind.PLAYLISTS, Kind.CHANNELS), board.shown());
        assertEquals(0, board.positionOf(Kind.VIDEOS));

        board.setChip(Chip.SERIES);
        assertEquals(Collections.singletonList(Kind.SERIES), board.shown());
        assertEquals(0, board.positionOf(Kind.SERIES));
    }

    @Test
    public void theBoardReordersWhenTheAddOnRanksTheSeriesFirst() {
        Board board = new Board(UtubotSearchRoute.Target.FILMS, Chip.ALL, BOTH);

        assertFalse(board.setSeriesFirst(false));
        assertTrue(board.setSeriesFirst(true));
        assertEquals(Kind.SERIES, board.shown().get(0));
        assertEquals(1, board.positionOf(Kind.FILMS));
    }

    @Test
    public void aFailedRowSaysTheHttpCodeOrAPlainWord() {
        assertEquals("HTTP 502", UtubotGlobalSearch.reasonOf("The backend returned HTTP 502"));
        assertEquals("HTTP 503", UtubotGlobalSearch.reasonOf("YouTube search returned HTTP 503"));
        assertEquals("No answer", UtubotGlobalSearch.reasonOf("The backend could not be reached (SocketTimeoutException)"));
        assertEquals("No answer", UtubotGlobalSearch.reasonOf(null));
    }

    @Test
    public void theRowThatCarriesTheNoteOfASourceThatAnsweredWithNothing() {
        Board board = new Board(UtubotSearchRoute.Target.YOUTUBE, Chip.ALL, BOTH);

        // The first YouTube row of the order, the film rows are not it
        assertEquals(Kind.VIDEOS, board.noteRow(Source.YOUTUBE));
        assertEquals(Kind.FILMS, board.noteRow(Source.STREMIO));

        // A chip keeps one kind: the note goes to the row that is on screen
        board.setChip(Chip.SHORTS);
        assertEquals(Kind.SHORT_VIDEOS, board.noteRow(Source.YOUTUBE));
        assertNull("the chip keeps no film row", board.noteRow(Source.STREMIO));

        // A row that went (its source is off) carries no note
        board.setChip(Chip.ALL);
        board.set(Kind.VIDEOS, State.EMPTY);
        assertEquals(Kind.SHORT_VIDEOS, board.noteRow(Source.YOUTUBE));
    }

    @Test
    public void theNoteKindIsTheFirstRowTheChipKeepsWhateverItsState() {
        Board board = new Board(UtubotSearchRoute.Target.YOUTUBE, Chip.ALL, BOTH);

        assertEquals(Kind.VIDEOS, board.noteKind(Source.YOUTUBE));

        // The rows of a query answered with nothing hold EMPTY, and the note kind is still the row the chip keeps (UTB-1250)
        board.set(Kind.VIDEOS, State.EMPTY);
        board.set(Kind.SHORT_VIDEOS, State.NOTHING);
        assertEquals(Kind.VIDEOS, board.noteKind(Source.YOUTUBE));

        board.setChip(Chip.SHORTS);
        assertEquals(Kind.SHORT_VIDEOS, board.noteKind(Source.YOUTUBE));

        board.setChip(Chip.SERIES);
        assertNull("the chip keeps no YouTube row", board.noteKind(Source.YOUTUBE));
        assertEquals(Kind.SERIES, board.noteKind(Source.STREMIO));

        board.setChip(Chip.YOUTUBE);
        assertNull(board.noteKind(Source.STREMIO));
    }

    @Test
    public void aRowThatAnsweredWithNothingStaysOnScreen() {
        Board board = new Board(UtubotSearchRoute.Target.YOUTUBE, Chip.ALL, BOTH);

        board.set(Kind.VIDEOS, State.NOTHING);

        assertTrue(board.isShown(Kind.VIDEOS));
        assertTrue(board.shown().contains(Kind.VIDEOS));
    }
}
