package com.liskovsoft.smartyoutubetv2.common.utubot;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNotEquals;
import static org.junit.Assert.assertTrue;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;

import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import java.io.IOException;
import java.util.List;

import io.reactivex.observers.TestObserver;

/** The stand-in source of the one search's YouTube side (emulator checks): its answer, its cards and where it runs */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotYouTubeSearchTest {
    private static final String ANSWER = "{\"rows\":["
            + "{\"kind\":\"videos\",\"items\":[{\"id\":\"v1\",\"title\":\"Long\",\"author\":\"A\",\"thumb\":\"http://t/1.png\",\"duration_s\":900},"
            + "{\"id\":\"v2\",\"title\":\"Short\",\"duration_s\":90}]},"
            + "{\"kind\":\"shorts\",\"items\":[{\"id\":\"s1\",\"title\":\"A short\"}]},"
            + "{\"kind\":\"playlists\",\"items\":[{\"id\":\"PL1\",\"title\":\"List\"}]},"
            + "{\"kind\":\"channels\",\"items\":[{\"id\":\"UC1\",\"title\":\"Chan\"}]},"
            + "{\"kind\":\"videos\",\"items\":[]}]}";

    private TinyHttpServer mServer;

    @Before
    public void setUp() throws IOException {
        mServer = new TinyHttpServer();
    }

    @After
    public void tearDown() {
        mServer.stop();
    }

    @Test
    public void theAnswerBecomesCardsThatSortIntoTheRows() throws IOException {
        List<UtubotYouTubeSearch.Page> pages = UtubotYouTubeSearch.parse(ANSWER);

        assertEquals("a row with no item gives no page", 4, pages.size());

        Video long_ = pages.get(0).group.getVideos().get(0);
        Video short_ = pages.get(0).group.getVideos().get(1);
        Video shorts = pages.get(1).group.getVideos().get(0);
        Video playlist = pages.get(2).group.getVideos().get(0);
        Video channel = pages.get(3).group.getVideos().get(0);

        assertEquals(UtubotGlobalSearch.Kind.VIDEOS, kind(long_));
        assertEquals(UtubotGlobalSearch.Kind.SHORT_VIDEOS, kind(short_));
        assertEquals(UtubotGlobalSearch.Kind.SHORTS, kind(shorts));
        assertEquals(UtubotGlobalSearch.Kind.PLAYLISTS, kind(playlist));
        assertEquals(UtubotGlobalSearch.Kind.CHANNELS, kind(channel));
        assertEquals("http://t/1.png", long_.cardImageUrl);
        assertEquals("A", long_.author);
    }

    @Test
    public void theSourceAsksTheStandInOffTheCallingThreadAndPassesTheWords() {
        String[] asked = new String[1];
        Thread[] on = new Thread[1];
        mServer.on("/youtube/search", request -> {
            asked[0] = request.query;
            on[0] = Thread.currentThread();
            return new TinyHttpServer.Response(200, ANSWER);
        });

        TestObserver<UtubotYouTubeSearch.Page> observer =
                UtubotYouTubeSearch.fixture("http://127.0.0.1:" + mServer.getPort()).search("lofi beats", 0).test();
        observer.awaitTerminalEvent();

        observer.assertNoErrors();
        observer.assertValueCount(4);
        assertTrue(asked[0].contains("q=lofi"));
        assertNotEquals("the request is not made on the thread that subscribed (the main thread of the app)", Thread.currentThread(), on[0]);
    }

    @Test
    public void aFailingStandInIsAnErrorOfTheSourceAndNothingElse() {
        mServer.on("/youtube/search", request -> new TinyHttpServer.Response(503, "{}"));

        TestObserver<UtubotYouTubeSearch.Page> observer =
                UtubotYouTubeSearch.fixture("http://127.0.0.1:" + mServer.getPort()).search("x", 0).test();
        observer.awaitTerminalEvent();

        observer.assertError(IOException.class);
    }

    private static UtubotGlobalSearch.Kind kind(Video video) {
        boolean isPlaylist = video.videoId == null && video.playlistId != null;

        return UtubotGlobalSearch.classify(video.isChannel(), isPlaylist, video.isShorts, video.getDurationMs());
    }
}
