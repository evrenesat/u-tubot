package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmStates.Entry;

import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import java.io.IOException;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

/** The TV copy of the film states: optimistic changes, the exclusion of like and dislike, the queue, the feed and the rows. */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotFilmStatesTest {
    private static final String FILM = "tt0111161";
    private static final String SHOW = "tt0944947";
    private Context mContext;
    private UtubotFilmStates mStates;

    @Before
    public void setUp() {
        mContext = RuntimeEnvironment.application;
        mContext.getSharedPreferences("utubot_film_states", Context.MODE_PRIVATE).edit().clear().commit();
        mContext.getSharedPreferences("utubot", Context.MODE_PRIVATE).edit().clear().commit();
        mStates = new UtubotFilmStates(mContext);
    }

    private void set(String title, String video, String state, boolean on, long at) {
        mStates.set(title, video, state, on, title.equals(SHOW) ? "series" : "movie", "Name " + title, "", at);
    }

    /** A server that keeps what it is sent and answers feed requests from a script */
    private static final class FakeServer implements UtubotFilmStatesSync.Source {
        final List<Entry> received = new ArrayList<>();
        List<Entry> feed = new ArrayList<>();
        long seq = 7;
        boolean down;
        boolean refuse;

        @Override
        public void put(Entry change) throws IOException {
            if (down) {
                throw new IOException("The backend could not be reached (IOException)");
            }

            if (refuse) {
                throw new IOException("The backend returned HTTP 400");
            }

            received.add(change);
        }

        @Override
        public UtubotFilmStatesSync.Feed states(long since) throws IOException {
            if (down) {
                throw new IOException("The backend could not be reached (IOException)");
            }

            return new UtubotFilmStatesSync.Feed(seq, false, since >= seq ? Collections.emptyList() : feed);
        }
    }

    @Test
    public void aToggleShowsAtOnceAndIsQueuedForTheServer() {
        set(FILM, "", UtubotFilmStates.WANT_TO_WATCH, true, 100);
        assertTrue(mStates.isOn(FILM, UtubotFilmStates.WANT_TO_WATCH));
        assertEquals(1, mStates.pending().size());
        set(FILM, "", UtubotFilmStates.WANT_TO_WATCH, false, 200);
        assertFalse(mStates.isOn(FILM, UtubotFilmStates.WANT_TO_WATCH));
        assertEquals("a second change to one state replaces the first in the queue", 1, mStates.pending().size());
        assertFalse(mStates.pending().get(0).on);
    }

    @Test
    public void likedAndDislikedExcludeEachOtherAndWatchedCombinesWithEither() {
        set(FILM, "", UtubotFilmStates.WATCHED, true, 100);
        set(FILM, "", UtubotFilmStates.LIKED, true, 110);
        set(FILM, "", UtubotFilmStates.DISLIKED, true, 120);
        assertFalse(mStates.isOn(FILM, UtubotFilmStates.LIKED));
        assertTrue(mStates.isDisliked(FILM));
        assertTrue(mStates.isOn(FILM, UtubotFilmStates.WATCHED));
        set(FILM, "", UtubotFilmStates.LIKED, true, 130);
        assertFalse(mStates.isDisliked(FILM));
    }

    @Test
    public void aSeriesIsWatchedPerEpisode() {
        set(SHOW, SHOW + ":1:2", UtubotFilmStates.WATCHED, true, 100);
        assertTrue(mStates.isOn(SHOW, SHOW + ":1:2", UtubotFilmStates.WATCHED));
        assertFalse(mStates.isOn(SHOW, SHOW + ":1:3", UtubotFilmStates.WATCHED));
        assertEquals("a series with a watched episode is in the Watched row", 1, mStates.titles(UtubotFilmStates.WATCHED).size());
        assertTrue(mStates.titles(UtubotFilmStates.LIKED).isEmpty());
    }

    @Test
    public void aRoundSendsTheQueueThenTakesTheServersFeed() throws IOException {
        set(FILM, "", UtubotFilmStates.LIKED, true, 100);
        FakeServer server = new FakeServer();
        server.feed = Arrays.asList(
                new Entry(FILM, "", UtubotFilmStates.LIKED, true, 100, "movie", "Name", ""),
                new Entry("tt0068646", "", UtubotFilmStates.WANT_TO_WATCH, true, 150, "movie", "Godfather", ""),
                new Entry("tt0109830", "", UtubotFilmStates.WANT_TO_WATCH, false, 160, "movie", "Gump", ""));

        assertTrue(UtubotFilmStatesSync.sync(mStates, server));
        assertEquals(1, server.received.size());
        assertTrue(mStates.pending().isEmpty());
        assertEquals(7, mStates.seq());
        assertEquals(Arrays.asList("tt0068646"), ids(mStates.titles(UtubotFilmStates.WANT_TO_WATCH)));
        assertFalse("nothing new after the cursor", UtubotFilmStatesSync.sync(mStates, server));
    }

    @Test
    public void aServerRemovalTakesTheStateAwayFromThisTv() throws IOException {
        set(FILM, "", UtubotFilmStates.WATCHED, true, 100);
        FakeServer server = new FakeServer();
        UtubotFilmStatesSync.sync(mStates, server);
        server.seq = 9;
        server.feed = Collections.singletonList(new Entry(FILM, "", UtubotFilmStates.WATCHED, false, 300, "movie", "", ""));
        UtubotFilmStatesSync.sync(mStates, server);
        assertFalse(mStates.isOn(FILM, UtubotFilmStates.WATCHED));
    }

    @Test
    public void aChangeStaysQueuedWhileTheServerIsDownAndGoesOutLater() throws IOException {
        set(FILM, "", UtubotFilmStates.DISLIKED, true, 100);
        FakeServer server = new FakeServer();
        server.down = true;

        try {
            UtubotFilmStatesSync.sync(mStates, server);
            org.junit.Assert.fail("a failed round says so");
        } catch (IOException expected) {
            // stays queued
        }

        assertEquals(1, mStates.pending().size());
        assertTrue("the optimistic value stays", mStates.isDisliked(FILM));
        server.down = false;
        UtubotFilmStatesSync.sync(mStates, server);
        assertTrue(mStates.pending().isEmpty());
        assertEquals(1, server.received.size());
    }

    @Test
    public void aChangeTheServerRefusesForGoodIsDroppedNotRetried() throws IOException {
        set("tt1", "", UtubotFilmStates.LIKED, true, 100);
        FakeServer server = new FakeServer();
        server.refuse = true;
        UtubotFilmStatesSync.sync(mStates, server);
        assertTrue(mStates.pending().isEmpty());
    }

    @Test
    public void aFeedNeverOverridesANewerChangeStillWaiting() throws IOException {
        set(FILM, "", UtubotFilmStates.LIKED, true, 100);
        mStates.applyFeed(Collections.singletonList(new Entry(FILM, "", UtubotFilmStates.LIKED, false, 50, "movie", "", "")), 3);
        assertTrue(mStates.isOn(FILM, UtubotFilmStates.LIKED));
    }

    @Test
    public void theLibraryRowsListWantWatchedAndLikedAfterContinueWatching() {
        set(FILM, "", UtubotFilmStates.WANT_TO_WATCH, true, 100);
        set(FILM, "", UtubotFilmStates.LIKED, true, 100);
        set("tt0068646", "", UtubotFilmStates.WATCHED, true, 200);
        List<UtubotFilmsBrowse.RowData> rows = UtubotFilmsBrowse.libraryRows(new UtubotFilmsProgress(mContext),
                new UtubotFilmsWatchlist(mContext), mStates, 1_000);
        List<String> titles = new ArrayList<>();

        for (UtubotFilmsBrowse.RowData row : rows) {
            titles.add(row.title);
        }

        assertEquals(Arrays.asList("Want to watch", "Watched", "Liked"), titles);
        Video card = rows.get(1).cards.get(0);
        assertEquals("tt0068646", card.filmCard.id);
    }

    @Test
    public void dislikedTitlesAreHiddenUnlessTheSettingShowsThem() {
        set(FILM, "", UtubotFilmStates.DISLIKED, true, 100);
        assertTrue(UtubotFilmStates.hides(mContext, FILM));
        assertFalse(UtubotFilmStates.hides(mContext, "tt0068646"));
        UtubotSettings.instance(mContext).setFilmsShowDisliked(true);
        assertFalse(UtubotFilmStates.hides(mContext, FILM));
    }

    @Test
    public void theMenuTogglesFlipTheStateAndQueueIt() {
        Video card = UtubotFilmsBrowse.card("movie", FILM, "One", "", "", 0f);
        List<String> labels = new ArrayList<>();

        for (UtubotFilmMenu.Entry entry : UtubotFilmMenu.entries(mContext, card, null)) {
            labels.add(entry.label);
        }

        assertEquals(Arrays.asList("Details", "Remove from Continue watching", "Mark watched", "Add to Want to watch", "Like", "Dislike"), labels);
        UtubotFilmMenu.entries(mContext, card, null).get(5).action.run();
        assertTrue(mStates.isDisliked(FILM));
        assertEquals("Remove dislike", UtubotFilmMenu.entries(mContext, card, null).get(5).label);
        UtubotFilmMenu.entries(mContext, card, null).get(4).action.run();
        assertTrue(mStates.isOn(FILM, UtubotFilmStates.LIKED));
        assertFalse(mStates.isDisliked(FILM));
    }

    @Test
    public void aSeriesMenuHasNoWholeSeriesWatched() {
        Video card = UtubotFilmsBrowse.card("series", SHOW, "Show", "", "", 0f);
        List<String> labels = new ArrayList<>();

        for (UtubotFilmMenu.Entry entry : UtubotFilmMenu.entries(mContext, card, null)) {
            labels.add(entry.label);
        }

        assertEquals(Arrays.asList("Details", "Remove from Continue watching", "Add to Want to watch", "Like", "Dislike"), labels);
    }

    private static List<String> ids(List<UtubotFilmStates.Title> titles) {
        List<String> ids = new ArrayList<>();

        for (UtubotFilmStates.Title title : titles) {
            ids.add(title.id);
        }

        return ids;
    }

    private void fillLibrary(int count) {
        for (int i = 0; i < count; i++) {
            mStates.set("tt" + i, "", i % 2 == 0 ? UtubotFilmStates.WATCHED : UtubotFilmStates.DISLIKED, true, "movie", "Name " + i, "p" + i, i);
        }
    }

    @Test
    public void hidesOverManyCardsParsesAtMostOnce() {
        fillLibrary(400);
        int before = UtubotFilmStates.parseCount();

        int hidden = 0;

        for (int i = 0; i < 400; i++) {
            if (UtubotFilmStates.hides(mContext, "tt" + i)) {
                hidden++;
            }
        }

        assertEquals(200, hidden);
        assertTrue(UtubotFilmStates.parseCount() - before <= 1);
    }

    @Test
    public void aFreshInstanceOverTheSameTextDoesNotParseAgain() {
        fillLibrary(50);
        UtubotFilmStates.hides(mContext, "tt1");
        int before = UtubotFilmStates.parseCount();

        for (int i = 0; i < 20; i++) {
            new UtubotFilmStates(mContext).isDisliked("tt1");
        }

        assertEquals(before, UtubotFilmStates.parseCount());
    }

    @Test
    public void aWriteShowsAtOnceInTheCachedCopy() {
        fillLibrary(10);
        assertTrue(mStates.isDisliked("tt1"));

        mStates.set("tt1", "", UtubotFilmStates.LIKED, true, "movie", "Name", "", 99);

        assertFalse(mStates.isDisliked("tt1"));
        assertTrue(mStates.isOn("tt1", UtubotFilmStates.LIKED));
        assertFalse(mStates.dislikedIds().contains("tt1"));
        assertTrue(mStates.dislikedIds().contains("tt3"));
    }

    @Test
    public void aChangedStoredTextIsParsedAgain() {
        fillLibrary(4);
        assertTrue(mStates.isDisliked("tt1"));

        mContext.getSharedPreferences("utubot_film_states", Context.MODE_PRIVATE).edit().clear().commit();

        assertFalse(mStates.isDisliked("tt1"));
    }

    @Test
    public void applyFeedAndSettleInvalidateTheCache() {
        set(FILM, "", UtubotFilmStates.WATCHED, true, 1);
        assertEquals(1, mStates.pending().size());

        mStates.settle(mStates.pending().get(0));
        assertEquals(0, mStates.pending().size());

        mStates.applyFeed(Arrays.asList(new Entry(SHOW, "", UtubotFilmStates.DISLIKED, true, 5, "series", "S", "")), 3);

        assertTrue(mStates.isDisliked(SHOW));
        assertTrue(mStates.dislikedIds().contains(SHOW));
    }
}
