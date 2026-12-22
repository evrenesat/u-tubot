package com.liskovsoft.smartyoutubetv2.common.app.presenters;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertTrue;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.VideoGroup;
import com.liskovsoft.smartyoutubetv2.common.app.models.search.MediaServiceSearchTagProvider;
import com.liskovsoft.smartyoutubetv2.common.app.models.search.vineyard.Tag;
import com.liskovsoft.smartyoutubetv2.common.app.views.SearchView;
import com.liskovsoft.smartyoutubetv2.common.utubot.TinyHttpServer;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsBrowse;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotGlobalSearch;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotGlobalSearch.Chip;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotPlayerLog;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotStremioClient;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotYouTubeSearch;

import org.junit.After;
import org.junit.Before;
import org.junit.Rule;
import org.junit.Test;
import org.junit.rules.TemporaryFolder;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import java.io.IOException;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;

import io.reactivex.Observable;
import io.reactivex.schedulers.Schedulers;
import io.reactivex.subjects.PublishSubject;

/**
 * The one search (#392): the rows fan out to their sources at once and fill independently, a failing source shows an error in its own
 * rows only, a chip narrows what is on screen, and the screen the search opened from orders the rows.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class SearchPresenterGlobalTest {
    private static final String SERIES_FIRST = "{\"connected\":true,\"rows\":["
            + "{\"title\":\"Series\",\"items\":[{\"id\":\"tt1\",\"type\":\"series\",\"name\":\"Dexter\",\"poster\":\"\"},"
            + "{\"id\":\"tt2\",\"type\":\"series\",\"name\":\"Dexter: Resurrection\",\"poster\":\"\"}]},"
            + "{\"title\":\"Movies\",\"items\":[{\"id\":\"tt3\",\"type\":\"movie\",\"name\":\"Dexter's Lab Movie\",\"poster\":\"\"}]}]}";
    private static final String MOVIES_FIRST = "{\"connected\":true,\"rows\":["
            + "{\"title\":\"Movies\",\"items\":[{\"id\":\"tt3\",\"type\":\"movie\",\"name\":\"Inception\",\"poster\":\"\"}]},"
            + "{\"title\":\"Series\",\"items\":[{\"id\":\"tt1\",\"type\":\"series\",\"name\":\"Inception Series\",\"poster\":\"\"}]}]}";

    private TinyHttpServer mServer;
    private ShelfView mView;
    private SearchPresenter mPresenter;
    private PublishSubject<UtubotYouTubeSearch.Page> mYouTube;
    private final List<List<UtubotYouTubeSearch.Page>> mNextPages = new ArrayList<>();

    @Rule
    public TemporaryFolder mFolder = new TemporaryFolder();

    @Before
    public void setUp() throws IOException {
        mServer = new TinyHttpServer();
        mServer.on("/v1/films/search", request -> new TinyHttpServer.Response(200, SERIES_FIRST));
        mView = Robolectric.buildActivity(ShelfView.class).setup().get();
        mPresenter = SearchPresenter.instance(mView);
        mPresenter.onFinish();
        mPresenter.onViewHidden();
        mPresenter.setView(mView);
        mPresenter.setFilmsSearchForTest(new UtubotStremioClient("http://127.0.0.1:" + mServer.getPort(), "t"),
                Schedulers.trampoline(), Schedulers.trampoline());
        mYouTube = PublishSubject.create();
        mPresenter.setYouTubeSearchForTest(new UtubotYouTubeSearch.Source() {
            @Override
            public Observable<UtubotYouTubeSearch.Page> search(String text, int options) {
                // A fresh subject per search: the retry of an error searches again (UTB-1250)
                mYouTube = PublishSubject.create();

                return mYouTube;
            }

            @Override
            public Observable<UtubotYouTubeSearch.Page> next(Object next) {
                return Observable.fromIterable(mNextPages.remove(0));
            }
        });
    }

    @After
    public void tearDown() {
        mPresenter.onFinish();
        mServer.stop();
    }

    @Test
    public void everyRowFillsWhenItsSourceAnswersAndASlowSourceNeverBlocksTheOthers() {
        mPresenter.startFilmsSearch(false);
        mPresenter.onSearch("dexter");

        assertEquals("every row is there at once, loading", 7, mView.titles().size());
        assertEquals(UtubotFilmsBrowse.TYPE_SEARCH_LOADING, mView.shelf("Videos").get(0).filmCard.type);

        // The films answered, YouTube did not: Series and Films hold their titles while the YouTube rows still load
        assertEquals(Arrays.asList("Dexter", "Dexter: Resurrection"), mView.names("Series"));
        assertEquals(Arrays.asList("Dexter's Lab Movie"), mView.names("Films"));
        assertEquals(UtubotFilmsBrowse.TYPE_SEARCH_LOADING, mView.shelf("Channels").get(0).filmCard.type);
        assertTrue(mView.progressShown);

        mYouTube.onNext(page(video("v1", 600), video("v2", 120), shorts("s1"), playlist("PL1"), channel("UC1")));

        assertEquals(Arrays.asList("v1"), mView.names("Videos"));
        assertEquals(Arrays.asList("v2"), mView.names("Short videos"));
        assertEquals(Arrays.asList("s1"), mView.names("Shorts"));
        assertEquals(Arrays.asList("PL1"), mView.names("Playlists"));
        assertEquals(Arrays.asList("UC1"), mView.names("Channels"));

        mYouTube.onComplete();
        assertFalse(mView.progressShown);
    }

    @Test
    public void aSearchFromFilmsOrdersSeriesAndFilmsFirstWithTheBetterRankedOnTop() {
        mPresenter.startFilmsSearch(false);
        mPresenter.onSearch("dexter");
        mYouTube.onNext(page(video("v1", 600)));
        mYouTube.onComplete();

        assertEquals(Arrays.asList("Series", "Films", "Videos"), mView.titles());
    }

    @Test
    public void aSearchFromFilmsPutsTheFilmsFirstWhenTheAddOnRanksThemHigher() throws IOException {
        mServer.on("/v1/films/search", request -> new TinyHttpServer.Response(200, MOVIES_FIRST));
        mPresenter.startFilmsSearch(false);
        mPresenter.onSearch("inception");
        mYouTube.onNext(page(video("v1", 600)));
        mYouTube.onComplete();

        assertEquals(Arrays.asList("Films", "Series", "Videos"), mView.titles());
    }

    @Test
    public void aSearchFromHomeShowsTheYouTubeRowsFirstAndThenAnyFilmMatches() {
        mPresenter.startSearch("lofi");
        mPresenter.setFilmsSearchForTest(new UtubotStremioClient("http://127.0.0.1:" + mServer.getPort(), "t"), Schedulers.trampoline(),
                Schedulers.trampoline());
        mPresenter.onSearch("lofi");
        mYouTube.onNext(page(video("v1", 600), playlist("PL1")));
        mYouTube.onComplete();

        assertEquals(Arrays.asList("Videos", "Playlists", "Series", "Films"), mView.titles());
    }

    @Test
    public void aFailingSourceShowsItsErrorInItsOwnRowsOnly() throws IOException {
        mServer.on("/v1/films/search", request -> new TinyHttpServer.Response(500, "{}"));
        mPresenter.startFilmsSearch(false);
        mPresenter.onSearch("dexter");
        mYouTube.onNext(page(video("v1", 600), playlist("PL1")));
        mYouTube.onComplete();

        Video error = mView.shelf("Films").get(0);
        assertEquals(UtubotFilmsBrowse.TYPE_SEARCH_ERROR, error.filmCard.type);
        assertTrue(error.secondTitle.toString().contains("HTTP 500"));
        assertEquals(UtubotFilmsBrowse.TYPE_SEARCH_ERROR, mView.shelf("Series").get(0).filmCard.type);
        assertEquals("YouTube is fine", Arrays.asList("v1"), mView.names("Videos"));
        assertEquals(Arrays.asList("PL1"), mView.names("Playlists"));
    }

    @Test
    public void aFailingYouTubeLeavesTheFilmRowsAlone() {
        mPresenter.startFilmsSearch(false);
        mPresenter.onSearch("dexter");
        mYouTube.onError(new IOException("YouTube search returned HTTP 503"));

        assertEquals(UtubotFilmsBrowse.TYPE_SEARCH_ERROR, mView.shelf("Videos").get(0).filmCard.type);
        assertEquals(UtubotFilmsBrowse.TYPE_SEARCH_ERROR, mView.shelf("Channels").get(0).filmCard.type);
        assertEquals(Arrays.asList("Dexter", "Dexter: Resurrection"), mView.names("Series"));
        assertFalse(mView.progressShown);
    }

    @Test
    public void pressingAnErrorRetriesOnlyItsSource() throws IOException {
        mServer.on("/v1/films/search", request -> new TinyHttpServer.Response(500, "{}"));
        mPresenter.startFilmsSearch(false);
        mPresenter.onSearch("dexter");
        mYouTube.onNext(page(video("v1", 600)));
        mYouTube.onComplete();
        mServer.on("/v1/films/search", request -> new TinyHttpServer.Response(200, SERIES_FIRST));

        mPresenter.onVideoItemClicked(mView.shelf("Films").get(0));

        assertEquals(Arrays.asList("Dexter's Lab Movie"), mView.names("Films"));
        assertEquals(Arrays.asList("v1"), mView.names("Videos"));
    }

    @Test
    public void aChipNarrowsTheResultsToItsKindFromWhatTheSourcesAlreadyAnswered() {
        mPresenter.startFilmsSearch(false);
        mPresenter.onSearch("dexter");
        mYouTube.onNext(page(video("v1", 600), playlist("PL1"), channel("UC1")));
        mYouTube.onComplete();

        mPresenter.onChipSelected(Chip.PLAYLISTS);
        assertEquals(Arrays.asList("Playlists"), mView.titles());

        mPresenter.onChipSelected(Chip.YOUTUBE);
        assertEquals(Arrays.asList("Videos", "Playlists", "Channels"), mView.titles());

        mPresenter.onChipSelected(Chip.SERIES);
        assertEquals(Arrays.asList("Series"), mView.titles());

        mPresenter.onChipSelected(Chip.ALL);
        assertEquals(Arrays.asList("Series", "Films", "Videos", "Playlists", "Channels"), mView.titles());
        assertEquals(Chip.ALL, mView.chip);
    }

    @Test
    public void allShowsAFewCardsAndMoreOpensTheChipWithTheFullRow() {
        mPresenter.startSearch("lofi");
        mPresenter.onSearch("lofi");
        Video[] many = new Video[UtubotGlobalSearch.ALL_ROW_LIMIT + 5];
        for (int i = 0; i < many.length; i++) {
            many[i] = playlist("PL" + i);
        }
        mYouTube.onNext(page(many));
        mYouTube.onComplete();

        List<Video> row = mView.shelf("Playlists");
        assertEquals(UtubotGlobalSearch.ALL_ROW_LIMIT + 1, row.size());
        Video more = row.get(row.size() - 1);
        assertEquals(UtubotFilmsBrowse.TYPE_SEARCH_MORE, more.filmCard.type);

        mPresenter.onVideoItemClicked(more);

        assertEquals(Chip.PLAYLISTS, mPresenter.getChip());
        assertEquals(many.length, mView.shelf("Playlists").size());
    }

    @Test
    public void aChipPagesTheNextPageIntoItsRowAndAllDoesNot() {
        mPresenter.startSearch("lofi");
        mPresenter.onSearch("lofi");
        Object token = new Object();
        mYouTube.onNext(new UtubotYouTubeSearch.Page(VideoGroup.from(new ArrayList<>(Arrays.asList(playlist("PL1")))), token));
        mYouTube.onComplete();
        mNextPages.add(Arrays.asList(page(playlist("PL2"), video("v9", 900))));

        mPresenter.onScrollEnd(mView.shelf("Playlists").get(0));
        assertEquals("All pages nothing: it ends in More", Arrays.asList("PL1"), mView.names("Playlists"));
        assertEquals(1, mNextPages.size());

        mPresenter.onChipSelected(Chip.PLAYLISTS);
        mPresenter.onScrollEnd(mView.shelf("Playlists").get(0));

        assertEquals(Arrays.asList("PL1", "PL2"), mView.names("Playlists"));
    }

    @Test
    public void aLongPressOnANoteOpensNoMenu() {
        mPresenter.startFilmsSearch(false);
        mPresenter.onSearch("dexter");

        Video loading = mView.shelf("Videos").get(0);
        assertNotNull(loading.filmCard);

        mPresenter.onVideoItemLongClicked(loading);
        mPresenter.onVideoItemClicked(loading);

        assertEquals("a loading note does nothing", UtubotFilmsBrowse.TYPE_SEARCH_LOADING, mView.shelf("Videos").get(0).filmCard.type);
    }

    // UTB-1250: an account whose search is refused (supervised, restricted) gets an answer with no card in it

    @Test
    public void aYouTubeAnswerWithNothingSaysSoInsteadOfLeavingTheScreenBlank() {
        mPresenter.startFilmsSearch(false);
        mPresenter.onSearch("dexter");
        mYouTube.onComplete();

        Video note = mView.shelf("Videos").get(0);
        assertEquals(UtubotFilmsBrowse.TYPE_SEARCH_NOTHING, note.filmCard.type);
        assertEquals("No results", note.title);
        assertEquals("YouTube returned nothing", note.secondTitle);
        assertFalse("the rows that hold nothing go", mView.titles().contains("Short videos"));
        assertFalse(mView.titles().contains("Shorts"));
        assertFalse(mView.titles().contains("Channels"));
        assertEquals("the film rows are untouched", Arrays.asList("Dexter", "Dexter: Resurrection"), mView.names("Series"));
        assertFalse(mView.progressShown);
    }

    @Test
    public void aYouTubeAnswerWhoseSectionHoldsNoCardSaysSo() {
        mPresenter.startFilmsSearch(false);
        mPresenter.onSearch("dexter");
        mYouTube.onNext(page());
        mYouTube.onComplete();

        assertEquals(UtubotFilmsBrowse.TYPE_SEARCH_NOTHING, mView.shelf("Videos").get(0).filmCard.type);
    }

    @Test
    public void theNoteGoesToTheRowTheChipKeeps() {
        mPresenter.startFilmsSearch(false);
        mPresenter.onSearch("dexter");
        mPresenter.onChipSelected(Chip.PLAYLISTS);
        mYouTube.onComplete();

        assertEquals(Collections.singletonList("Playlists"), mView.titles());
        assertEquals(UtubotFilmsBrowse.TYPE_SEARCH_NOTHING, mView.shelf("Playlists").get(0).filmCard.type);
    }

    @Test
    public void theNoteFollowsTheChipAfterTheAnswerSoTheScreenNeverGoesBlank() {
        mPresenter.startFilmsSearch(false);
        mPresenter.onSearch("dexter");
        mPresenter.onChipSelected(Chip.SERIES);
        mYouTube.onComplete();

        assertEquals("the chip that keeps no YouTube row shows only the film row", Collections.singletonList("Series"), mView.titles());

        mPresenter.onChipSelected(Chip.ALL);
        assertEquals(UtubotFilmsBrowse.TYPE_SEARCH_NOTHING, mView.shelf("Videos").get(0).filmCard.type);

        mPresenter.onChipSelected(Chip.SHORTS);
        assertEquals(Collections.singletonList("Short videos"), mView.titles());
        assertEquals(UtubotFilmsBrowse.TYPE_SEARCH_NOTHING, mView.shelf("Short videos").get(0).filmCard.type);

        mPresenter.onChipSelected(Chip.PLAYLISTS);
        assertEquals(Collections.singletonList("Playlists"), mView.titles());
        assertEquals(UtubotFilmsBrowse.TYPE_SEARCH_NOTHING, mView.shelf("Playlists").get(0).filmCard.type);

        mPresenter.onChipSelected(Chip.ALL);
        assertEquals(UtubotFilmsBrowse.TYPE_SEARCH_NOTHING, mView.shelf("Videos").get(0).filmCard.type);
    }

    @Test
    public void aChipThatKeepsNoYouTubeRowShowsNoNoteWhenTheAnswerIsNothing() {
        mPresenter.startFilmsSearch(false);
        mPresenter.onSearch("dexter");
        mPresenter.onChipSelected(Chip.SERIES);
        mYouTube.onComplete();

        assertEquals(Collections.singletonList("Series"), mView.titles());
        assertEquals("the film row holds its cards, not a note", Arrays.asList("Dexter", "Dexter: Resurrection"), mView.names("Series"));
        assertFalse(mView.progressShown);
    }

    @Test
    public void theAnswerWithNothingLeavesOneLineInThePlayerLog() {
        UtubotPlayerLog.useForTesting(UtubotPlayerLog.createForTesting(mFolder.getRoot(), 16, 4096, 1));

        try {
            mPresenter.startFilmsSearch(false);
            mPresenter.onSearch("dexter");
            mYouTube.onComplete();

            boolean logged = false;
            for (String line : UtubotPlayerLog.tail(10)) {
                logged |= line.contains("search.empty") && line.contains("cards=0");
            }

            assertTrue("the empty answer is one line of the player log", logged);
        } finally {
            UtubotPlayerLog.useForTesting(null);
        }
    }

    @Test
    public void anAnswerWithCardsLeavesNoNote() {
        mPresenter.startFilmsSearch(false);
        mPresenter.onSearch("dexter");
        mYouTube.onNext(page(video("v1", 600)));
        mYouTube.onComplete();

        assertEquals(Arrays.asList("v1"), mView.names("Videos"));
        assertEquals("a row that filled has no note", 1, mView.shelf("Videos").size());
    }

    @Test
    public void aRetryAfterAnErrorThatAnswersWithNothingNotesIt() {
        mPresenter.startSearch("lofi");
        mPresenter.onSearch("lofi");
        mYouTube.onNext(page(video("v1", 600)));
        mYouTube.onError(new IOException("YouTube search returned HTTP 503"));

        Video error = mView.shelf("Short videos").get(0);
        assertEquals(UtubotFilmsBrowse.TYPE_SEARCH_ERROR, error.filmCard.type);

        // The retry takes the counters of the attempt back to zero, so an empty retry ends in the note, not a blank screen
        mPresenter.onVideoItemClicked(error);
        mYouTube.onComplete();

        assertEquals(UtubotFilmsBrowse.TYPE_SEARCH_NOTHING, mView.shelf("Videos").get(0).filmCard.type);
    }

    private static UtubotYouTubeSearch.Page page(Video... videos) {
        return new UtubotYouTubeSearch.Page(VideoGroup.from(new ArrayList<>(Arrays.asList(videos))), null);
    }

    private static Video video(String id, long seconds) {
        Video video = new Video();
        video.videoId = id;
        video.title = id;
        video.setDurationMs(seconds * 1000L);

        return video;
    }

    private static Video shorts(String id) {
        Video video = video(id, 30);
        video.isShorts = true;

        return video;
    }

    private static Video playlist(String id) {
        Video video = new Video();
        video.playlistId = id;
        video.title = id;

        return video;
    }

    private static Video channel(String id) {
        Video video = new Video();
        video.channelId = id;
        video.title = id;

        return video;
    }

    /** A search screen that keeps its shelves the way the real one does (replace at a place, append) */
    public static class ShelfView extends android.app.Activity implements SearchView {
        final List<VideoGroup> shelves = new ArrayList<>();
        boolean progressShown;
        Chip chip;

        @Override
        public void updateSearch(VideoGroup group) {
            if (group.getAction() == VideoGroup.ACTION_REPLACE) {
                shelves.removeIf(shelf -> shelf.getId() == group.getId());

                if (group.isEmpty()) {
                    return;
                }

                shelves.add(Math.min(group.getPosition(), shelves.size()), group);
            } else if (group.getAction() == VideoGroup.ACTION_APPEND) {
                for (VideoGroup shelf : shelves) {
                    if (shelf.getId() == group.getId()) {
                        for (Video video : group.getVideos()) {
                            shelf.add(video);
                        }
                    }
                }
            }
        }

        List<String> titles() {
            List<String> titles = new ArrayList<>();
            for (VideoGroup shelf : shelves) {
                titles.add(shelf.getTitle());
            }
            return titles;
        }

        List<Video> shelf(String title) {
            for (VideoGroup shelf : shelves) {
                if (title.equals(shelf.getTitle())) {
                    return shelf.getVideos();
                }
            }
            throw new AssertionError("no row " + title + " in " + titles());
        }

        List<String> names(String title) {
            List<String> names = new ArrayList<>();
            for (Video video : shelf(title)) {
                names.add(video.title);
            }
            return names;
        }

        @Override public void clearSearch() { shelves.clear(); }
        @Override public void clearSearchTags() { }
        @Override public void removeSearchTag(Tag tag) { }
        @Override public void setTagsProvider(MediaServiceSearchTagProvider provider) { }
        @Override public void showProgressBar(boolean show) { progressShown = show; }
        @Override public void startSearch(String searchText) { }
        @Override public String getSearchText() { return null; }
        @Override public void startVoiceRecognition() { }
        @Override public void finishReally() { }
        @Override public void showChips(List<Chip> chips, Chip selected) { chip = selected; }
    }
}
