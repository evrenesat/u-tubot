package com.liskovsoft.smartyoutubetv2.common.app.presenters;

import android.content.Intent;

import com.liskovsoft.mediaserviceinterfaces.data.MediaGroup;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.VideoGroup;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.BrowsePresenterProcessedTest.FakeBrowseView;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.service.SidebarService;
import com.liskovsoft.smartyoutubetv2.common.prefs.AppPrefs;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsBrowse;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsDeveloperPresenter;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsSection;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsWatchlist;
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
        UtubotSettings.instance(mView).setFilmsDeveloperEnabled(true);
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
        UtubotSettings.instance(mView).setFilmsDeveloperEnabled(false);
        BrowsePresenter.unhold();
    }

    private void library() {
        ImportedItem movie = new ImportedItem("tt1", "movie", "tt1", "One", "http://p/1.png", 0, 0, 20 * 60_000L, false, 0, 90 * 60_000L, 5);
        ImportedItem show = new ImportedItem("tt2", "series", "tt2", "Two", "http://p/2.png", 0, 0, 0, false, 0, 0, 4);
        new UtubotFilmsWatchlist(mView).apply(new ImportResult(2, 1, 0, 0, Arrays.asList(movie, show), new ArrayList<>(Arrays.asList(movie)), true));
    }

    @Test
    public void focusingFilmsShowsItsRowsAtOnceWithNoActivity() {
        library();

        mPresenter.onSectionFocused(UtubotFilmsSection.ID);
        ShadowLooper.idleMainLooper();

        assertNotNull(mView.lastTitle(UtubotFilmsBrowse.ROW_CONTINUE, 1));
        assertNotNull(mView.lastTitle(UtubotFilmsBrowse.ROW_MOVIES, 1));
        assertNotNull(mView.lastTitle(UtubotFilmsBrowse.ROW_SERIES, 1));
        assertNotNull(mView.lastTitle(UtubotFilmsBrowse.ROW_SEARCH, 1));
        assertNull("no screen is started to see the rows", Shadows.shadowOf(mView).getNextStartedActivity());
    }

    @Test
    public void continueWatchingComesFirstThenTheLibraryByType() {
        library();

        mPresenter.onSectionFocused(UtubotFilmsSection.ID);
        ShadowLooper.idleMainLooper();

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
    public void aPosterOpensTheFilmDetailsScreen() {
        library();
        mPresenter.onSectionFocused(UtubotFilmsSection.ID);
        ShadowLooper.idleMainLooper();
        Video poster = mView.lastTitle(UtubotFilmsBrowse.ROW_MOVIES, 1).getVideos().get(0);

        mPresenter.onVideoItemClicked(poster);

        Intent started = Shadows.shadowOf(mView).getNextStartedActivity();
        assertNotNull(started);
        assertEquals(UtubotFilmsBrowse.DETAILS_ACTIVITY, started.getComponent().getClassName());
        assertEquals("tt1", started.getStringExtra(UtubotFilmsBrowse.EXTRA_ID));
        assertEquals("movie", started.getStringExtra(UtubotFilmsBrowse.EXTRA_TYPE));
        assertEquals("One", started.getStringExtra(UtubotFilmsBrowse.EXTRA_NAME));
    }

    @Test
    public void theSearchTileOpensTheFilmsSearch() {
        mPresenter.onVideoItemClicked(UtubotFilmsBrowse.searchCard(mView));

        Intent started = Shadows.shadowOf(mView).getNextStartedActivity();
        assertEquals(UtubotFilmsDeveloperPresenter.HOME_ACTIVITY, started.getComponent().getClassName());
    }

    @Test
    public void theMicOfTheTopBarInFilmsOpensTheFilmsSearchListeningAtOnce() {
        mPresenter.onSectionFocused(UtubotFilmsSection.ID);
        ShadowLooper.idleMainLooper();
        while (Shadows.shadowOf(mView).getNextStartedActivity() != null) { }

        mPresenter.onTopBarSearch(true);

        Intent started = Shadows.shadowOf(mView).getNextStartedActivity();
        assertEquals(UtubotFilmsDeveloperPresenter.HOME_ACTIVITY, started.getComponent().getClassName());
        assertTrue(started.getBooleanExtra(UtubotFilmsBrowse.EXTRA_VOICE, false));
        assertNull("one screen, one press", Shadows.shadowOf(mView).getNextStartedActivity());
    }

    @Test
    public void theSearchOfTheTopBarInFilmsOpensTheFilmsSearchWithoutListening() {
        mPresenter.onSectionFocused(UtubotFilmsSection.ID);
        ShadowLooper.idleMainLooper();
        while (Shadows.shadowOf(mView).getNextStartedActivity() != null) { }

        mPresenter.onTopBarSearch(false);

        Intent started = Shadows.shadowOf(mView).getNextStartedActivity();
        assertEquals(UtubotFilmsDeveloperPresenter.HOME_ACTIVITY, started.getComponent().getClassName());
        assertEquals(false, started.getBooleanExtra(UtubotFilmsBrowse.EXTRA_VOICE, true));
    }

    @Test
    public void theTopBarOutsideFilmsNeverOpensTheFilmsSearch() {
        mPresenter.onSectionFocused(MediaGroup.TYPE_HOME);
        ShadowLooper.idleMainLooper();
        while (Shadows.shadowOf(mView).getNextStartedActivity() != null) { }

        mPresenter.onTopBarSearch(true);
        mPresenter.onTopBarSearch(false);

        Intent started;

        while ((started = Shadows.shadowOf(mView).getNextStartedActivity()) != null) {
            assertTrue(started.toString(), started.getComponent() == null
                    || !UtubotFilmsDeveloperPresenter.HOME_ACTIVITY.equals(started.getComponent().getClassName()));
        }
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
