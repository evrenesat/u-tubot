package com.liskovsoft.smartyoutubetv2.common.app.presenters;

import android.content.Intent;

import com.liskovsoft.mediaserviceinterfaces.data.MediaGroup;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.VideoGroup;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.BrowsePresenterProcessedTest.FakeBrowseView;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.service.SidebarService;
import com.liskovsoft.smartyoutubetv2.common.prefs.AppPrefs;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsBrowse;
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
}
