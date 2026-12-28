package com.liskovsoft.smartyoutubetv2.common.app.presenters;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.VideoGroup;
import com.liskovsoft.smartyoutubetv2.common.app.models.search.MediaServiceSearchTagProvider;
import com.liskovsoft.smartyoutubetv2.common.app.models.search.vineyard.Tag;
import com.liskovsoft.smartyoutubetv2.common.app.views.SearchView;
import com.liskovsoft.smartyoutubetv2.common.utubot.TinyHttpServer;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsBrowse;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotGlobalSearch;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotScreenShare;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotScreenState;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotStremioClient;

import io.reactivex.schedulers.Schedulers;

import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import java.io.IOException;
import java.util.ArrayList;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

/**
 * One search screen for the whole app: Films searches the owner's films and series in it (the Movies and Series rows and a "Search YouTube
 * instead" card), and a mic press records once, after the screen is shown (#367).
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class SearchPresenterFilmsTest {
    private TinyHttpServer mServer;
    private RecordingView mView;
    private SearchPresenter mPresenter;

    @Before
    public void setUp() throws IOException {
        mServer = new TinyHttpServer();
        mServer.on("/v1/films/search", request -> new TinyHttpServer.Response(200,
                "{\"connected\":true,\"rows\":[{\"title\":\"Movies\",\"items\":[{\"id\":\"tt0000001\",\"type\":\"movie\",\"name\":\"Night Harbour\",\"poster\":\"\"}]},"
                        + "{\"title\":\"Series\",\"items\":[{\"id\":\"tt0000002\",\"type\":\"series\",\"name\":\"Harbour Lights\",\"poster\":\"\"}]}]}"));
        mView = Robolectric.buildActivity(RecordingView.class).setup().get();
        mPresenter = SearchPresenter.instance(mView);
        mPresenter.onFinish();
        mPresenter.onViewHidden();
        mPresenter.setView(mView);
        UtubotScreenShare.setScreen(UtubotScreenState.SEARCH);
        mPresenter.setFilmsSearchForTest(new UtubotStremioClient("http://127.0.0.1:" + mServer.getPort(), "t"),
                Schedulers.trampoline(), Schedulers.trampoline());
    }

    @After
    public void tearDown() {
        mPresenter.onFinish();
        mServer.stop();
    }

    @Test
    public void aNewYouTubeSearchLeavesFilmsMode() {
        mPresenter.startFilmsSearch(false);
        mPresenter.onFinish();
        mPresenter.startSearch("x");
        assertFalse(mPresenter.isFilmsMode());
    }

    @Test
    public void startingFilmsSearchShowsTheFilmsSearchWithItsAllChipAsTheFilter() {
        mPresenter.startFilmsSearch(false);

        assertEquals(UtubotGlobalSearch.Chip.ALL.label, UtubotScreenShare.snapshot().extras.filter);
        assertTrue(mPresenter.isFilmsMode());
    }

    @Test
    public void aChipChangeSetsTheFilterToTheChipLabel() {
        mPresenter.startFilmsSearch(false);
        mPresenter.onSearch("harbour");

        mPresenter.onChipSelected(UtubotGlobalSearch.Chip.SERIES);

        assertEquals("Series", UtubotScreenShare.snapshot().extras.filter);
    }

    @Test
    public void aChipChangeBackToAllKeepsTheAllFilter() {
        mPresenter.startFilmsSearch(false);
        mPresenter.onSearch("harbour");
        mPresenter.onChipSelected(UtubotGlobalSearch.Chip.FILMS);

        mPresenter.onChipSelected(UtubotGlobalSearch.Chip.ALL);

        assertEquals(UtubotGlobalSearch.Chip.ALL.label, UtubotScreenShare.snapshot().extras.filter);
    }

    @Test
    public void leavingTheSearchClearsTheFilter() {
        mPresenter.startFilmsSearch(false);
        mPresenter.onSearch("harbour");
        mPresenter.onChipSelected(UtubotGlobalSearch.Chip.SERIES);

        mPresenter.onFinish();

        assertNull(UtubotScreenShare.snapshot().extras.filter);
    }

    @Test
    public void aNewYouTubeSearchSetsTheAllFilterNotTheFilmsOne() {
        mPresenter.startFilmsSearch(false);
        mPresenter.onFinish();

        mPresenter.startSearch("x");

        assertEquals(UtubotGlobalSearch.Chip.ALL.label, UtubotScreenShare.snapshot().extras.filter);
        assertFalse(mPresenter.isFilmsMode());
    }

    @Test
    public void theFirstMicPressRecordsOnceAfterTheScreenIsShownNotBefore() {
        mPresenter.startFilmsSearch(true);

        assertEquals("not while the screen is being built", 0, mView.voiceStarts);
        assertTrue(mPresenter.isVoicePending());

        mPresenter.onViewShown();
        assertEquals(1, mView.voiceStarts);

        mPresenter.onViewShown();
        assertEquals("a later resume does not record again", 1, mView.voiceStarts);
    }

    @Test
    public void aSwitchOfScreensBeforeTheSearchScreenIsShownCancelsNothingAndRecordsOnce() {
        mPresenter.startFilmsSearch(true);

        // the screen of the press goes to the background, the search screen is created
        mPresenter.onViewHidden();
        mPresenter.onViewInitialized();
        assertEquals(0, mView.voiceStarts);
        assertTrue(mPresenter.isVoicePending());

        mPresenter.onViewShown();
        assertEquals(1, mView.voiceStarts);
        assertFalse(mPresenter.isVoicePending());
    }

    @Test
    public void aMicPressOnAScreenAlreadyShownRecordsAtOnce() {
        mPresenter.onViewShown();

        mPresenter.startFilmsSearch(true);

        assertEquals(1, mView.voiceStarts);
    }

    @Test
    public void theSearchedTitlesCarryTheScoresTheServerAnswers() {
        mView.getSharedPreferences("utubot_films_ratings", android.content.Context.MODE_PRIVATE).edit().clear().commit();
        mServer.on("/v1/films/ratings", request -> new TinyHttpServer.Response(200,
                "{\"enabled\":true,\"items\":[{\"id\":\"tt0000001\",\"type\":\"movie\",\"imdb\":8.9,\"rt_critics\":91,\"rt_audience\":87},"
                        + "{\"id\":\"tt0000002\",\"type\":\"series\",\"imdb\":7.4,\"rt_critics\":0,\"rt_audience\":0}]}"));

        mPresenter.startFilmsSearch(false);
        mPresenter.onSearch("harbour");

        assertEquals("IMDb 8.9 · RT 91%", badgeOf("Night Harbour"));
        assertEquals("IMDb 7.4", badgeOf("Harbour Lights"));
    }

    /** The badge the search last drew on the poster of a title (the rows are drawn again when the scores land) */
    private String badgeOf(String title) {
        String badge = null;

        for (VideoGroup group : mView.groups) {
            for (Video video : group.getVideos()) {
                if (title.equals(video.title)) {
                    badge = video.badge;
                }
            }
        }

        return badge;
    }

    public static class RecordingView extends android.app.Activity implements SearchView {
        final List<VideoGroup> groups = new ArrayList<>();
        int voiceStarts;
        int clears;
        boolean progressShown;

        @Override public void updateSearch(VideoGroup group) { groups.add(group); }
        @Override public void clearSearch() { clears++; groups.clear(); }
        @Override public void clearSearchTags() { }
        @Override public void removeSearchTag(Tag tag) { }
        @Override public void setTagsProvider(MediaServiceSearchTagProvider provider) { }
        @Override public void showProgressBar(boolean show) { progressShown = show; }
        @Override public void startSearch(String searchText) { }
        @Override public String getSearchText() { return null; }
        @Override public void startVoiceRecognition() { voiceStarts++; }
        @Override public void finishReally() { }
    }
}
