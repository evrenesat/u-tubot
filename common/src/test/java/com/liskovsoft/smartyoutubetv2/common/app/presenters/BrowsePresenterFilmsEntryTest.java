package com.liskovsoft.smartyoutubetv2.common.app.presenters;

import android.content.Intent;

import com.liskovsoft.mediaserviceinterfaces.data.MediaGroup;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.VideoGroup;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.BrowsePresenterProcessedTest.FakeBrowseView;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.service.SidebarService;
import com.liskovsoft.smartyoutubetv2.common.prefs.AppPrefs;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotBrowseCache;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsBrowse;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsCatalog;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsProgress;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsSection;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsWatchlist;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotSearchRoute;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotSettings;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotStremioClient.ImportResult;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotStremioClient.ImportedItem;

import org.junit.After;
import org.junit.Assume;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.Shadows;
import org.robolectric.annotation.Config;
import org.robolectric.shadows.ShadowLooper;

import com.liskovsoft.smartyoutubetv2.common.utubot.TinyHttpServer;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

/**
 * Films is a real section of the main browse screen: focusing its rail item shows its rows at once (no activity, no second press),
 * and a poster opens the film details screen.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class BrowsePresenterFilmsEntryTest {
    private FakeBrowseView mView;
    private BrowsePresenter mPresenter;

    @Before
    public void setUp() {
        Assume.assumeTrue(UtubotSettings.isBuiltIn());
        BrowsePresenter.unhold();
        mView = Robolectric.buildActivity(FakeBrowseView.class).setup().get();
        UtubotSettings.instance(mView).setUrl("");
        mView.getSharedPreferences("utubot_films_watchlist", 0).edit().clear().commit();
        forgetFilmsProgress();
        UtubotBrowseCache.instance(mView).invalidate();
        AppPrefs.instance(mView).setSidebarData("");
        SidebarService.instance(mView).onProfileChanged();
        SidebarService.instance(mView).enableSection(UtubotFilmsSection.ID, true);
        mPresenter = BrowsePresenter.instance(mView);
        mPresenter.setView(mView);
        mPresenter.onViewInitialized();
    }

    @After
    public void tearDown() {
        BrowsePresenter.unhold();
    }

    private void library() {
        ImportedItem movie = new ImportedItem("tt1", "movie", "tt1", "One", "http://p/1.png", 0, 0, 20 * 60_000L, false, 0, 90 * 60_000L, 5);
        ImportedItem show = new ImportedItem("tt2", "series", "tt2", "Two", "http://p/2.png", 0, 0, 0, false, 0, 0, 4);
        new UtubotFilmsWatchlist(mView).apply(new ImportResult(2, 1, 0, 0, Arrays.asList(movie, show), new ArrayList<>(Arrays.asList(movie)), true));
    }

    private void forgetFilmsProgress() {
        for (String prefs : new String[] {"utubot_films_progress", "utubot_films_progress_sync", "utubot_films_episodes",
                "utubot_films_episode_times", "utubot_films_episode_names", "utubot_films_episode_requests",
                "utubot_films_dismissed", "utubot_films_progress_base", "utubot_films_progress_conflicts", "utubot_films_continue"}) {
            mView.getSharedPreferences(prefs, 0).edit().clear().commit();
        }
    }

    private void seriesEpisodeInProgress() {
        library();
        UtubotFilmsProgress progress = new UtubotFilmsProgress(mView);
        progress.save("tt2:1:1", "series", "tt2", "Two", "http://p/2.png", 1, 1, 20 * 60_000L, 45 * 60_000L, System.currentTimeMillis());
        progress.rememberEpisodes("tt2", Arrays.asList(new UtubotFilmsCatalog.Episode(1, 1, "Premiere"),
                new UtubotFilmsCatalog.Episode(1, 2, "Second")));
    }

    private void awaitIdle() throws InterruptedException {
        long deadline = System.currentTimeMillis() + 8_000;

        while (System.currentTimeMillis() < deadline) {
            ShadowLooper.idleMainLooper();

            if (!mPresenter.hasPendingActions()) {
                return;
            }

            Thread.sleep(20);
        }

        throw new AssertionError("the presenter's actions did not finish");
    }

    private void quiet(long ms) throws InterruptedException {
        long deadline = System.currentTimeMillis() + ms;

        while (System.currentTimeMillis() < deadline) {
            ShadowLooper.idleMainLooper();
            Thread.sleep(20);
        }
    }

    private Video lastContinueCard(String titleId) {
        List<VideoGroup> updates = mView.updatesSince(0);

        for (int i = updates.size() - 1; i >= 0; i--) {
            VideoGroup group = updates.get(i);

            if (!UtubotFilmsBrowse.ROW_CONTINUE.equals(group.getTitle())) {
                continue;
            }

            for (Video card : group.getVideos()) {
                if (card.filmCard != null && titleId.equals(card.filmCard.id)) {
                    return card;
                }
            }
        }

        return null;
    }

    @Test
    public void aResumeWithUnchangedProgressDrawsNothing() throws Exception {
        seriesEpisodeInProgress();
        mPresenter.onSectionFocused(UtubotFilmsSection.ID);
        awaitTitle(UtubotFilmsBrowse.ROW_SEARCH);
        awaitIdle();
        Video card = lastContinueCard("tt2");
        assertNotNull("the series episode is on the Continue watching row", card);
        assertEquals("S01E01 - 25 min left", card.secondTitle);

        int before = mView.updateCount();
        mPresenter.onViewResumed();
        awaitIdle();

        assertEquals("nothing is drawn when the Continue watching cards are unchanged", before, mView.updateCount());
    }

    @Test
    public void aResumeAfterTheEpisodeFinishedDrawsTheRowsOnceAndNamesTheNextEpisode() throws Exception {
        seriesEpisodeInProgress();
        mPresenter.onSectionFocused(UtubotFilmsSection.ID);
        awaitTitle(UtubotFilmsBrowse.ROW_SEARCH);
        awaitIdle();
        int before = mView.updateCount();

        new UtubotFilmsProgress(mView).save("tt2:1:1", "series", "tt2", "Two", "http://p/2.png", 1, 1,
                45 * 60_000L, 45 * 60_000L, System.currentTimeMillis());

        mPresenter.onViewResumed();
        awaitIdle();

        int redraws = 0;

        for (VideoGroup group : mView.updatesSince(before)) {
            if (group.getAction() == VideoGroup.ACTION_REPLACE) {
                redraws++;
            }
        }

        assertEquals("the rows are drawn once", 1, redraws);

        Video card = lastContinueCard("tt2");
        assertNotNull("the series episode is on the Continue watching row", card);
        assertEquals("tt2", card.filmCard.id);
        assertEquals(1, card.filmCard.season);
        assertEquals(2, card.filmCard.episode);
        assertEquals("Next: S01E02 Second", card.secondTitle);
    }

    @Test
    public void aResumeOnAnotherSectionDrawsNothing() throws Exception {
        seriesEpisodeInProgress();
        mPresenter.onSectionFocused(MediaGroup.TYPE_SETTINGS);
        quiet(300);
        int before = mView.updateCount();

        mPresenter.onViewResumed();
        quiet(500);

        assertEquals("the Films rows are not drawn when another section is shown", before, mView.updateCount());
    }

    @Test
    public void focusingFilmsShowsItsRowsAtOnceWithNoActivity() throws Exception {
        library();

        mPresenter.onSectionFocused(UtubotFilmsSection.ID);
        awaitTitle(UtubotFilmsBrowse.ROW_SEARCH);

        assertNotNull(mView.lastTitle(UtubotFilmsBrowse.ROW_CONTINUE, 1));
        assertNotNull(mView.lastTitle(UtubotFilmsBrowse.ROW_MOVIES, 1));
        assertNotNull(mView.lastTitle(UtubotFilmsBrowse.ROW_SERIES, 1));
        assertNotNull(mView.lastTitle(UtubotFilmsBrowse.ROW_SEARCH, 1));
        assertNull("no screen is started to see the rows", Shadows.shadowOf(mView).getNextStartedActivity());
    }

    @Test
    public void continueWatchingComesFirstThenTheLibraryByType() throws Exception {
        library();

        mPresenter.onSectionFocused(UtubotFilmsSection.ID);
        awaitTitle(UtubotFilmsBrowse.ROW_SEARCH);

        java.util.List<String> titles = new ArrayList<>();

        for (VideoGroup group : mView.updatesSince(0)) {
            if (group.getTitle() != null && !"Films".equals(group.getTitle()) && !titles.contains(group.getTitle())) {
                titles.add(group.getTitle());
            }
        }

        assertEquals(Arrays.asList(UtubotFilmsBrowse.ROW_CONTINUE, UtubotFilmsBrowse.ROW_MOVIES, UtubotFilmsBrowse.ROW_SERIES, UtubotFilmsBrowse.ROW_SEARCH),
                titles);
    }

    @Test
    public void aPosterOpensTheFilmDetailsScreen() throws Exception {
        library();
        mPresenter.onSectionFocused(UtubotFilmsSection.ID);
        awaitTitle(UtubotFilmsBrowse.ROW_SEARCH);
        Video poster = mView.lastTitle(UtubotFilmsBrowse.ROW_MOVIES, 1).getVideos().get(0);

        mPresenter.onVideoItemClicked(poster);

        Intent started = Shadows.shadowOf(mView).getNextStartedActivity();
        assertNotNull(started);
        assertEquals(UtubotFilmsBrowse.DETAILS_ACTIVITY, started.getComponent().getClassName());
        assertEquals("tt1", started.getStringExtra(UtubotFilmsBrowse.EXTRA_ID));
        assertEquals("movie", started.getStringExtra(UtubotFilmsBrowse.EXTRA_TYPE));
        assertEquals("One", started.getStringExtra(UtubotFilmsBrowse.EXTRA_NAME));
        assertEquals("Back from the details screen goes back to this screen, as it was (UTB-1258)",
                mView.getClass().getName(), started.getStringExtra(UtubotFilmsBrowse.EXTRA_PARENT));
    }

    private void settle() {
        ShadowLooper.idleMainLooper();
        while (Shadows.shadowOf(mView).getNextStartedActivity() != null) { }
    }

    /** No screen of its own for films: whatever was started is not a films home */
    private void assertNoFilmsWindow() {
        Intent started;

        while ((started = Shadows.shadowOf(mView).getNextStartedActivity()) != null) {
            assertTrue(started.toString(), started.getComponent() == null || !started.getComponent().getClassName().endsWith("FilmsHomeActivity"));
        }
    }

    @Test
    public void theSearchTileOpensTheOneSearchScreenInFilmsMode() {
        SearchPresenter.instance(mView).onFinish();
        mPresenter.onVideoItemClicked(UtubotFilmsBrowse.searchCard(mView));

        assertNoFilmsWindow();
        assertTrue(SearchPresenter.instance(mView).isFilmsMode());
    }

    @Test
    public void theMicOfTheTopBarInFilmsOpensTheOneSearchScreenInFilmsMode() {
        mPresenter.onSectionFocused(UtubotFilmsSection.ID);
        settle();
        SearchPresenter.instance(mView).onViewHidden();

        mPresenter.onTopBarSearch(true);

        assertNoFilmsWindow();
        assertTrue(SearchPresenter.instance(mView).isFilmsMode());
    }

    @Test
    public void theSearchOfTheTopBarInFilmsOpensFilmsModeWithoutListening() {
        mPresenter.onSectionFocused(UtubotFilmsSection.ID);
        settle();

        mPresenter.onTopBarSearch(false);

        assertTrue(SearchPresenter.instance(mView).isFilmsMode());
        assertTrue(!SearchPresenter.instance(mView).isVoicePending());
    }

    @Test
    public void everyEntryFromFilmsOpensFilmsMode() {
        mPresenter.onSectionFocused(UtubotFilmsSection.ID);
        settle();

        for (UtubotSearchRoute.Entry entry : new UtubotSearchRoute.Entry[] {UtubotSearchRoute.Entry.TOP_BAR_SEARCH, UtubotSearchRoute.Entry.TOP_BAR_MIC,
                UtubotSearchRoute.Entry.SEARCH_KEY, UtubotSearchRoute.Entry.VOICE_KEY, UtubotSearchRoute.Entry.LETTER_KEY, UtubotSearchRoute.Entry.GLOBAL_KEY}) {
            SearchPresenter.instance(mView).onFinish();
            mPresenter.startSearchFrom(entry, entry == UtubotSearchRoute.Entry.TOP_BAR_MIC || entry == UtubotSearchRoute.Entry.VOICE_KEY, true);
            assertTrue("entry " + entry, SearchPresenter.instance(mView).isFilmsMode());
        }
    }

    @Test
    public void everyEntryFromAnotherSectionOrScreenSearchesYouTube() {
        mPresenter.onSectionFocused(MediaGroup.TYPE_HOME);
        settle();

        for (UtubotSearchRoute.Entry entry : UtubotSearchRoute.Entry.values()) {
            SearchPresenter.instance(mView).onFinish();
            mPresenter.startSearchFrom(entry, false, true);
            assertTrue("entry " + entry, !SearchPresenter.instance(mView).isFilmsMode());
        }

        mPresenter.onSectionFocused(UtubotFilmsSection.ID);
        settle();

        for (UtubotSearchRoute.Entry entry : UtubotSearchRoute.Entry.values()) {
            SearchPresenter.instance(mView).onFinish();
            mPresenter.startSearchFrom(entry, false, false);
            assertTrue("not on the browse screen: " + entry, !SearchPresenter.instance(mView).isFilmsMode());
        }
    }

    @Test
    public void theSearchKeyWithTheFocusInsideAFilmsRowStillOpensFilmsMode() {
        library();
        mPresenter.onSectionFocused(UtubotFilmsSection.ID);
        settle();

        // The focus moves from the rail into a row: the section stays Films
        mPresenter.onVideoItemSelected(UtubotFilmsBrowse.card("movie", "tt1", "One", "", "", 0f));
        mPresenter.startSearchFrom(UtubotSearchRoute.Entry.SEARCH_KEY, false, true);

        assertTrue(SearchPresenter.instance(mView).isFilmsMode());
    }

    @Test
    public void theSearchTileOpensFilmsModeAndAMicPressFromItListensOnce() {
        mPresenter.onSectionFocused(UtubotFilmsSection.ID);
        settle();
        SearchPresenter.instance(mView).onViewHidden();

        UtubotFilmsBrowse.onClicked(mView, UtubotFilmsBrowse.searchCard(mView));

        assertTrue(SearchPresenter.instance(mView).isFilmsMode());
        assertTrue(!SearchPresenter.instance(mView).isVoicePending());
    }

    @Test
    public void aLetterKeyOpensFilmsModeOnlyInFilms() {
        mPresenter.onSectionFocused(MediaGroup.TYPE_HOME);
        settle();
        assertTrue(!mPresenter.onLetterKey());

        mPresenter.onSectionFocused(UtubotFilmsSection.ID);
        settle();
        assertTrue(mPresenter.onLetterKey());
        assertTrue(SearchPresenter.instance(mView).isFilmsMode());
    }

    @Test
    public void theTopBarOutsideFilmsNeverUsesFilmsMode() {
        mPresenter.onSectionFocused(MediaGroup.TYPE_HOME);
        settle();

        mPresenter.onTopBarSearch(true);
        assertTrue(!SearchPresenter.instance(mView).isFilmsMode());
        mPresenter.onTopBarSearch(false);
        assertTrue(!SearchPresenter.instance(mView).isFilmsMode());
    }

    @Test
    public void aLongPressOnAPosterOpensNoYouTubeMenu() {
        Video poster = UtubotFilmsBrowse.card("movie", "tt1", "One", "", "", 0f);

        mPresenter.onVideoItemLongClicked(poster);

        assertNull(Shadows.shadowOf(mView).getNextStartedActivity());
        assertTrue(true);
    }

    @Test
    public void theAddonCatalogRowsFollowTheLibraryRowsInStremiosOrderAndTheSearchTileIsLast() throws Exception {
        TinyHttpServer server = new TinyHttpServer();

        try {
            server.on("/v1/films/library", request -> new TinyHttpServer.Response(200, "{\"connected\":false,\"items\":[],\"continue\":[]}"));
            server.on("/v1/films/catalog", request -> {
                if (request.path.endsWith("/catalogs")) {
                    return new TinyHttpServer.Response(200, "{\"connected\":true,\"rows\":["
                            + "{\"key\":\"0:movie:top\",\"title\":\"Popular - Movies\",\"addon\":\"Cinemeta\",\"pageable\":true},"
                            + "{\"key\":\"0:series:top\",\"title\":\"Popular - Series\",\"addon\":\"Cinemeta\",\"pageable\":false}]}");
                }

                return new TinyHttpServer.Response(200, "{\"items\":[{\"id\":\"tt" + (request.query.contains("skip=0") ? "11" : "22")
                        + "\",\"type\":\"movie\",\"name\":\"Poster\",\"poster\":\"\"}],\"has_more\":true}");
            });
            UtubotSettings.instance(mView).setUrl("http://127.0.0.1:" + server.getPort());
            UtubotSettings.instance(mView).setToken("tok");
            library();

            mPresenter.onSectionFocused(UtubotFilmsSection.ID);
            awaitTitle(UtubotFilmsBrowse.ROW_SEARCH);

            java.util.List<String> titles = new ArrayList<>();

            for (VideoGroup group : mView.updatesSince(0)) {
                if (group.getTitle() != null && !"Films".equals(group.getTitle()) && !titles.contains(group.getTitle())) {
                    titles.add(group.getTitle());
                }
            }

            assertEquals(Arrays.asList(UtubotFilmsBrowse.ROW_CONTINUE, UtubotFilmsBrowse.ROW_MOVIES, UtubotFilmsBrowse.ROW_SERIES,
                    "Popular - Movies", "Popular - Series", UtubotFilmsBrowse.ROW_SEARCH), titles);

            // Scrolling to the end of an add-on row appends its next page to the same row
            VideoGroup row = mView.lastTitle("Popular - Movies", 1);
            Video last = row.getVideos().get(0);
            int before = mView.updateCount();
            mPresenter.onScrollEnd(last);
            long deadline = System.currentTimeMillis() + 5_000;

            while (mView.updateCount() == before && System.currentTimeMillis() < deadline) {
                ShadowLooper.idleMainLooper();
                Thread.sleep(20);
            }

            VideoGroup appended = mView.updatesSince(before).get(0);
            assertEquals("Popular - Movies", appended.getTitle());
            assertEquals("tt22", appended.getVideos().get(0).filmCard.id);
            assertEquals(row.getId(), appended.getId());
        } finally {
            server.stop();
            UtubotSettings.instance(mView).setUrl("");
            UtubotSettings.instance(mView).setToken("");
        }
    }

    private void awaitTitle(String title) throws InterruptedException {
        long deadline = System.currentTimeMillis() + 8_000;

        while (System.currentTimeMillis() < deadline) {
            ShadowLooper.idleMainLooper();

            if (mView.lastTitle(title, 1) != null) {
                return;
            }

            Thread.sleep(20);
        }

        throw new AssertionError("the rows did not load: " + title);
    }

    /**
     * The backend of the add-on rows: an empty library, one pageable catalog row and the scores server, which
     * answers a score for every id it is asked for. The ids of every ask are collected in {@code asks}.
     */
    private TinyHttpServer addonRowAndScores(List<String> asks) throws Exception {
        TinyHttpServer server = new TinyHttpServer();

        server.on("/v1/films/library", request -> new TinyHttpServer.Response(200, "{\"connected\":false,\"items\":[],\"continue\":[]}"));
        server.on("/v1/films/catalog", request -> {
            if (request.path.endsWith("/catalogs")) {
                return new TinyHttpServer.Response(200, "{\"connected\":true,\"rows\":["
                        + "{\"key\":\"0:movie:top\",\"title\":\"Popular - Movies\",\"addon\":\"Cinemeta\",\"pageable\":true}]}");
            }

            return new TinyHttpServer.Response(200, "{\"items\":[{\"id\":\"tt" + (request.query.contains("skip=0") ? "0000011" : "0000022")
                    + "\",\"type\":\"movie\",\"name\":\"Poster\",\"poster\":\"\"}],\"has_more\":true}");
        });
        server.on("/v1/films/ratings", request -> {
            asks.add(request.query);
            StringBuilder items = new StringBuilder("{\"enabled\":true,\"items\":[");
            boolean first = true;

            for (String id : idsAsked(request.query).split(",")) {
                if (!first) {
                    items.append(',');
                }

                first = false;
                items.append("{\"id\":\"").append(id).append("\",\"imdb\":8.9}");
            }

            return new TinyHttpServer.Response(200, items.append("]}").toString());
        });

        UtubotSettings.instance(mView).setUrl("http://127.0.0.1:" + server.getPort());
        UtubotSettings.instance(mView).setToken("tok");

        return server;
    }

    private static String idsAsked(String query) {
        try {
            return java.net.URLDecoder.decode(query.substring(query.indexOf('=') + 1), "UTF-8");
        } catch (java.io.UnsupportedEncodingException e) {
            throw new AssertionError(e);
        }
    }

    private static boolean askedFor(List<String> asks, String id) {
        for (String query : asks) {
            for (String asked : idsAsked(query).split(",")) {
                if (id.equals(asked)) {
                    return true;
                }
            }
        }

        return false;
    }

    /** Scrolls to the end of the add-on row and waits for its next page to be drawn; the id of that row */
    private int scrollToEndOfTheAddonRow() throws InterruptedException {
        int rowId = mView.lastTitle("Popular - Movies", 1).getId();
        Video last = mView.lastTitle("Popular - Movies", 1).getVideos().get(0);
        int before = mView.updateCount();
        mPresenter.onScrollEnd(last);
        long deadline = System.currentTimeMillis() + 5_000;

        while (mView.updateCount() == before && System.currentTimeMillis() < deadline) {
            ShadowLooper.idleMainLooper();
            Thread.sleep(20);
        }

        assertTrue("the next page of the add-on row was not drawn", mView.updateCount() > before);

        return rowId;
    }

    @Test
    public void thePageAScrollBroughtAsksTheServerForTheScoresOfItsTitles() throws Exception {
        List<String> asks = Collections.synchronizedList(new ArrayList<>());
        TinyHttpServer server = addonRowAndScores(asks);

        try {
            mPresenter.onSectionFocused(UtubotFilmsSection.ID);
            awaitTitle(UtubotFilmsBrowse.ROW_SEARCH);
            scrollToEndOfTheAddonRow();

            long deadline = System.currentTimeMillis() + 5_000;

            while (System.currentTimeMillis() < deadline && !askedFor(asks, "tt0000022")) {
                ShadowLooper.idleMainLooper();
                Thread.sleep(20);
            }

            assertTrue("the titles of the page a scroll brought are asked for, as the first page's are: " + asks,
                    askedFor(asks, "tt0000022"));
        } finally {
            server.stop();
            UtubotSettings.instance(mView).setUrl("");
            UtubotSettings.instance(mView).setToken("");
        }
    }

    /**
     * Two scrolls in a row: the second draws its page and starts its own ask while the first is still collecting
     * titles off the main thread. The first ask reads the rows drawn when it started (a snapshot), so the page the
     * second scroll brings does not corrupt it, and every page is asked for.
     */
    @Test
    public void twoScrollsEachAskForTheScoresOfThePageTheyBrought() throws Exception {
        List<String> asks = Collections.synchronizedList(new ArrayList<>());
        TinyHttpServer server = new TinyHttpServer();

        server.on("/v1/films/library", request -> new TinyHttpServer.Response(200, "{\"connected\":false,\"items\":[],\"continue\":[]}"));
        server.on("/v1/films/catalog", request -> {
            if (request.path.endsWith("/catalogs")) {
                return new TinyHttpServer.Response(200, "{\"connected\":true,\"rows\":["
                        + "{\"key\":\"0:movie:top\",\"title\":\"Popular - Movies\",\"addon\":\"Cinemeta\",\"pageable\":true}]}");
            }

            String id = request.query.contains("skip=2") ? "tt0000003" : request.query.contains("skip=1") ? "tt0000002" : "tt0000001";
            return new TinyHttpServer.Response(200, "{\"items\":[{\"id\":\"" + id + "\",\"type\":\"movie\",\"name\":\"Poster\",\"poster\":\"\"}],\"has_more\":true}");
        });
        server.on("/v1/films/ratings", request -> {
            asks.add(request.query);
            StringBuilder items = new StringBuilder("{\"enabled\":true,\"items\":[");
            boolean first = true;

            for (String id : idsAsked(request.query).split(",")) {
                if (!first) {
                    items.append(',');
                }

                first = false;
                items.append("{\"id\":\"").append(id).append("\",\"imdb\":8.9}");
            }

            return new TinyHttpServer.Response(200, items.append("]}").toString());
        });

        UtubotSettings.instance(mView).setUrl("http://127.0.0.1:" + server.getPort());
        UtubotSettings.instance(mView).setToken("tok");

        try {
            mPresenter.onSectionFocused(UtubotFilmsSection.ID);
            awaitTitle(UtubotFilmsBrowse.ROW_SEARCH);
            scrollToEndOfTheAddonRow();
            scrollToEndOfTheAddonRow();

            long deadline = System.currentTimeMillis() + 5_000;

            while (System.currentTimeMillis() < deadline && !(askedFor(asks, "tt0000002") && askedFor(asks, "tt0000003"))) {
                ShadowLooper.idleMainLooper();
                Thread.sleep(20);
            }

            assertTrue("the page the first scroll brought is asked for: " + asks, askedFor(asks, "tt0000002"));
            assertTrue("the page the second scroll brought is asked for too: " + asks, askedFor(asks, "tt0000003"));
        } finally {
            server.stop();
            UtubotSettings.instance(mView).setUrl("");
            UtubotSettings.instance(mView).setToken("");
        }
    }

    @Test
    public void theScoresLandingLeaveTheRowsOnScreenWhereTheyStand() throws Exception {
        List<String> asks = Collections.synchronizedList(new ArrayList<>());
        TinyHttpServer server = addonRowAndScores(asks);

        try {
            mPresenter.onSectionFocused(UtubotFilmsSection.ID);
            awaitTitle(UtubotFilmsBrowse.ROW_SEARCH);
            int rowId = scrollToEndOfTheAddonRow();
            int afterAppend = mView.updateCount();
            long deadline = System.currentTimeMillis() + 5_000;
            VideoGroup synced = null;

            while (System.currentTimeMillis() < deadline) {
                ShadowLooper.idleMainLooper();

                for (VideoGroup group : mView.updatesSince(afterAppend)) {
                    // A redraw of the whole section clears it: the page a viewer scrolled to is gone and the focus
                    // goes back to the top of the section. The scores land on the rows that are there.
                    assertTrue("the rows are not drawn again when the scores land", group.getAction() != VideoGroup.ACTION_REPLACE);

                    if (group.getAction() == VideoGroup.ACTION_SYNC && group.getId() == rowId && hasScoredPoster(group, "tt0000022")) {
                        synced = group;
                    }
                }

                if (synced != null) {
                    break;
                }

                Thread.sleep(20);
            }

            assertNotNull("the score that landed is on the poster of the page a scroll brought", synced);
        } finally {
            server.stop();
            UtubotSettings.instance(mView).setUrl("");
            UtubotSettings.instance(mView).setToken("");
        }
    }

    @Test
    public void aRowDrawnAgainAfterTheLibraryChangedStillShowsThePageAScrollBrought() throws Exception {
        List<String> asks = Collections.synchronizedList(new ArrayList<>());
        TinyHttpServer server = addonRowAndScores(asks);

        try {
            mPresenter.onSectionFocused(UtubotFilmsSection.ID);
            awaitTitle(UtubotFilmsBrowse.ROW_SEARCH);
            scrollToEndOfTheAddonRow();
            int before = mView.updateCount();

            // A redraw for another reason than the scores: the library changed, the view was reopened
            mPresenter.onSectionFocused(UtubotFilmsSection.ID);
            long deadline = System.currentTimeMillis() + 5_000;
            int redrawn = -1;

            while (System.currentTimeMillis() < deadline && redrawn < 0) {
                ShadowLooper.idleMainLooper();
                List<VideoGroup> updates = mView.updatesSince(before);

                for (int i = 0; i < updates.size(); i++) {
                    if (updates.get(i).getAction() == VideoGroup.ACTION_REPLACE) {
                        redrawn = before + i;
                        break;
                    }
                }

                Thread.sleep(20);
            }

            assertTrue("the section is drawn again", redrawn >= 0);

            List<String> shown = new ArrayList<>();

            for (VideoGroup group : mView.updatesSince(redrawn)) {
                if ("Popular - Movies".equals(group.getTitle())) {
                    for (Video video : group.getVideos()) {
                        if (video.filmCard != null && !shown.contains(video.filmCard.id)) {
                            shown.add(video.filmCard.id);
                        }
                    }
                }
            }

            assertEquals("the whole row is drawn again, the page a scroll brought included",
                    Arrays.asList("tt0000011", "tt0000022"), shown);
        } finally {
            server.stop();
            UtubotSettings.instance(mView).setUrl("");
            UtubotSettings.instance(mView).setToken("");
        }
    }

    @Test
    public void aFreshServerCopySkipsThePerTvEpisodeFetch() throws Exception {
        forgetFilmsProgress();
        String continueBody = "{\"seq\":1,\"items\":[{\"title_id\":\"tt9\",\"type\":\"series\",\"name\":\"Show\",\"poster\":\"\","
                + "\"kind\":\"next\",\"id\":\"tt9:1:2\",\"season\":1,\"episode\":2,\"episode_title\":\"Two\","
                + "\"position_ms\":0,\"duration_ms\":0,\"updated_ms\":1,\"device\":\"Den\",\"reason\":null}],"
                + "\"hidden\":[],\"episodes\":{\"tt9\":[{\"season\":1,\"episode\":1,\"name\":\"One\",\"released_ms\":1},"
                + "{\"season\":1,\"episode\":2,\"name\":\"Two\",\"released_ms\":2}]}}";
        mView.getSharedPreferences("utubot_films_continue", 0).edit()
                .putString("body", continueBody).putString("etag", "\"list-1\"")
                .putLong("fetched_at", System.currentTimeMillis()).commit();
        UtubotFilmsProgress progress = new UtubotFilmsProgress(mView);
        progress.save("tt9:1:1", "series", "tt9", "Show", "", 1, 1, 45 * 60_000L, 45 * 60_000L, System.currentTimeMillis());

        List<String> catalogAsks = Collections.synchronizedList(new ArrayList<>());
        TinyHttpServer catalogServer = new TinyHttpServer();
        catalogServer.on("/meta/", request -> {
            catalogAsks.add(request.path);

            return new TinyHttpServer.Response(200, "{\"meta\":{\"videos\":[]}}");
        });
        TinyHttpServer server = new TinyHttpServer();
        server.on("/v1/films/", request -> {
            String path = request.path;

            if (path.equals("/v1/films/library")) {
                return new TinyHttpServer.Response(200, "{\"connected\":false,\"items\":[],\"continue\":[]}");
            }

            if (path.equals("/v1/films/states")) {
                return new TinyHttpServer.Response(200, "{\"seq\":0,\"items\":[]}");
            }

            if (path.equals("/v1/films/prefs/progress")) {
                return new TinyHttpServer.Response(200, "{\"progress_conflict\":\"ask\"}");
            }

            if (path.equals("/v1/films/progress/conflicts")) {
                return new TinyHttpServer.Response(200, "{\"items\":[]}");
            }

            if (path.equals("/v1/films/progress")) {
                return new TinyHttpServer.Response(200, "{\"seq\":0,\"items\":[],\"more\":false}");
            }

            if (path.equals("/v1/films/continue")) {
                return new TinyHttpServer.Response(200, continueBody);
            }

            if (path.equals("/v1/films/catalogs")) {
                return new TinyHttpServer.Response(200, "{\"connected\":false,\"rows\":[]}");
            }

            if (path.equals("/v1/films/ratings")) {
                return new TinyHttpServer.Response(200, "{\"enabled\":false,\"items\":[]}");
            }

            return new TinyHttpServer.Response(200, "{\"items\":[],\"has_more\":false}");
        });
        UtubotSettings.instance(mView).setUrl("http://127.0.0.1:" + server.getPort());
        UtubotSettings.instance(mView).setToken("tok");
        UtubotSettings.instance(mView).setFilmsCatalogUrl("http://127.0.0.1:" + catalogServer.getPort());

        try {
            mPresenter.onSectionFocused(UtubotFilmsSection.ID);
            awaitTitle(UtubotFilmsBrowse.ROW_SEARCH);
            awaitIdle();
            quiet(100);

            assertEquals("the per-TV catalogue episode fetch is not called while a fresh server copy exists", 0, catalogAsks.size());
            assertTrue("the TV filled its episode cache from the server answer", progress.episodesStoredAt("tt9") > 0);
            assertEquals("Two", progress.episodeName("tt9", 1, 2));
            Video card = lastContinueCard("tt9");
            assertNotNull("the row draws the server's card", card);
            assertEquals("Next: S01E02 Two", card.secondTitle);
        } finally {
            server.stop();
            catalogServer.stop();
            UtubotSettings.instance(mView).setUrl("");
            UtubotSettings.instance(mView).setToken("");
            UtubotSettings.instance(mView).setFilmsCatalogUrl("");
        }
    }

    private static boolean hasScoredPoster(VideoGroup group, String id) {
        for (Video video : group.getVideos()) {
            // The badge and the IMDb number land together: the screen report reads film.imdb, so a poster that shows
            // its score must carry it on the card too, not only on the badge
            if (video.filmCard != null && id.equals(video.filmCard.id)
                    && "IMDb 8.9".equals(video.badge) && video.filmCard.imdb == 8.9) {
                return true;
            }
        }

        return false;
    }
}
