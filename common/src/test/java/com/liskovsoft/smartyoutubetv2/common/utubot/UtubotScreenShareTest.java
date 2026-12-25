package com.liskovsoft.smartyoutubetv2.common.utubot;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.views.PlaybackView;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import java.lang.reflect.Proxy;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotScreenShareTest {
    private static Video video(String id) {
        Video video = new Video();
        video.videoId = id;
        video.title = "Title " + id;
        return video;
    }

    @Test
    public void theSearchQueryIsKeptOnlyOnASearchScreen() {
        UtubotScreenShare.setScreen(UtubotScreenState.SEARCH);
        UtubotScreenShare.setQuery("lo-fi");
        assertEquals("lo-fi", UtubotScreenShare.snapshot().query);

        UtubotScreenShare.setScreen(UtubotScreenState.BROWSE);
        assertNull(UtubotScreenShare.snapshot().query);
    }

    @Test
    public void anEmptyQueryIsNoQuery() {
        UtubotScreenShare.setScreen(UtubotScreenState.SEARCH);
        UtubotScreenShare.setQuery("");
        assertNull(UtubotScreenShare.snapshot().query);
    }

    @Test
    public void theVisibleCardsAreTheOnesGivenWithTheFocusedOne() {
        List<Video> visible = new ArrayList<>();
        for (int i = 0; i < 40; i++) {
            visible.add(video("vid" + String.format("%08d", i)));
        }

        UtubotScreenShare.setFocus(visible.get(0), visible);
        UtubotScreenReporter.Snapshot snapshot = UtubotScreenShare.snapshot();

        assertEquals("vid00000000", snapshot.focused.videoId);
        assertEquals(UtubotScreenState.VISIBLE_MAX, snapshot.visible.size());
        assertEquals("vid00000029", snapshot.visible.get(29).videoId);
    }

    @Test
    public void aScreenChangeClearsTheFocusAndTheCards() {
        UtubotScreenShare.setFocus(video("abcdefghijk"), Collections.singletonList(video("abcdefghijk")));
        UtubotScreenShare.setScreen(UtubotScreenState.CHANNEL);

        UtubotScreenReporter.Snapshot snapshot = UtubotScreenShare.snapshot();
        assertTrue(snapshot.visible.isEmpty());
        assertNull(snapshot.focused);
        assertEquals(UtubotScreenState.CHANNEL, snapshot.screen);
    }

    @Test
    public void theLivePositionIsReadFromThePlayerBeforeEachSend() {
        final long[] position = {1_000};
        PlaybackView player = (PlaybackView) Proxy.newProxyInstance(PlaybackView.class.getClassLoader(),
                new Class<?>[]{PlaybackView.class}, (proxy, method, args) -> {
                    switch (method.getName()) {
                        case "getPositionMs":
                            return position[0];
                        case "getDurationMs":
                            return 1_200_000L;
                        case "isPlaying":
                            return true;
                        case "getSpeed":
                            return 1.5f;
                        default:
                            return null;
                    }
                });

        UtubotScreenShare.setPlayback(new UtubotScreenState.Playback("abcdefghijk", "T", 1, 1200, false, null), player);
        position[0] = 615_000;
        UtubotScreenShare.refreshPlayback();

        UtubotScreenState.Playback playback = UtubotScreenShare.snapshot().playback;
        assertEquals(615, playback.positionS, 0.001);
        assertEquals(1200, playback.durationS, 0.001);
        assertFalse(playback.paused);
        assertEquals("abcdefghijk", playback.videoId);
        assertEquals(1.5, playback.speed, 0.0001);
        assertTrue(UtubotScreenShare.snapshot().sampledAtMs >= 0);
    }

    @Test
    public void awayKeepsThePlayersFactsAndTheNextScreenReplacesIt() {
        UtubotScreenShare.setScreen(UtubotScreenState.PLAYER);
        UtubotScreenShare.setPlayback(new UtubotScreenState.Playback("abcdefghijk", "T", 5, 100, false, null), null);
        UtubotScreenShare.setAway();

        UtubotScreenReporter.Snapshot snapshot = UtubotScreenShare.snapshot();
        assertEquals(UtubotScreenState.AWAY, snapshot.screen);
        assertTrue(UtubotScreenShare.isAway());
        assertNotNull(snapshot.playback);

        UtubotScreenShare.setScreen(UtubotScreenState.PLAYER);
        assertFalse(UtubotScreenShare.isAway());
        assertNotNull(UtubotScreenShare.snapshot().playback);
    }

    @Test
    public void theRefreshWithoutAPlayerKeepsThePlayback() {
        UtubotScreenShare.setPlayback(new UtubotScreenState.Playback("abcdefghijk", "T", 5, 100, true, null), null);
        UtubotScreenShare.refreshPlayback();

        assertEquals(5, UtubotScreenShare.snapshot().playback.positionS, 0.001);
    }

    @Test
    public void aFilmPlayingIsRecognised() {
        assertFalse(UtubotScreenShare.isFilmPlaying());

        UtubotFilmPlay film = new UtubotFilmPlay("tt0111161", "movie", "tt0111161", "The Film", null, 0, 0,
                "https://stream.example/a.mkv", "a.mkv", 0, 0);
        UtubotScreenShare.setPlayback(new UtubotScreenState.Playback(null, null, 0, 100, false, film), null);
        assertTrue(UtubotScreenShare.isFilmPlaying());

        UtubotScreenShare.setPlayback(null, null);
        assertFalse(UtubotScreenShare.isFilmPlaying());
    }

    @Test
    public void leavingThePlayerClearsThePlayback() {
        UtubotScreenShare.setScreen(UtubotScreenState.PLAYER);
        UtubotScreenShare.setPlayback(new UtubotScreenState.Playback("abcdefghijk", "T", 5, 100, false, null), null);
        assertNotNull(UtubotScreenShare.snapshot().playback);

        UtubotScreenShare.setScreen(UtubotScreenState.BROWSE);

        assertNull(UtubotScreenShare.snapshot().playback);
    }

    @Test
    public void aFilmStaysUntilTheFilmScreenLeaves() {
        UtubotFilmPlay film = new UtubotFilmPlay("tt0111161", "movie", "tt0111161", "The Film", null, 0, 0,
                "https://stream.example/a.mkv", "a.mkv", 0, 0);
        UtubotScreenShare.setScreen(UtubotScreenState.FILM);
        UtubotScreenShare.setPlayback(new UtubotScreenState.Playback(null, null, 5, 100, false, film), null);

        UtubotScreenShare.setScreen(UtubotScreenState.FILM);
        assertNotNull(UtubotScreenShare.snapshot().playback);
    }

    @Test
    public void browsingFilmsThenThePlayerLeavesNoSectionInThePayload() throws Exception {
        UtubotScreenShare.setScreen(UtubotScreenState.BROWSE);
        UtubotScreenShare.setSection(new UtubotScreenState.Section(28, "Films"));
        UtubotScreenShare.setRows(Collections.singletonList(new UtubotScreenState.Row("Films", Collections.emptyList(), true)));
        assertEquals("Films", UtubotScreenShare.snapshot().extras.section.label);

        UtubotScreenShare.setScreen(UtubotScreenState.PLAYER);
        UtubotScreenReporter.Snapshot snapshot = UtubotScreenShare.snapshot();

        assertNull(snapshot.extras.section);
        assertTrue(snapshot.extras.rows.isEmpty());
        assertFalse(UtubotScreenState.build(snapshot.screen, snapshot.query, snapshot.focused, snapshot.visible, snapshot.playback,
                1, -1, -1, snapshot.extras).has("section"));
    }

    @Test
    public void aFilmCardIsNotInTheVisibleListButCanBeFocused() {
        Video film = new Video();
        film.filmCard = new UtubotFilmCard("movie", "tt0111161", "The Film", "https://img.example/p.jpg");
        film.title = "The Film";

        UtubotScreenShare.setFocus(film, Arrays.asList(film, video("abcdefghijk")));

        UtubotScreenReporter.Snapshot snapshot = UtubotScreenShare.snapshot();

        assertEquals(UtubotScreenState.KIND_MOVIE, snapshot.focused.kind);
        assertEquals("tt0111161", snapshot.focused.videoId);
        assertEquals(1, snapshot.visible.size());
        assertEquals("abcdefghijk", snapshot.visible.get(0).videoId);
    }

    @Test
    public void theDetailSurvivesAScreenKindReportedAfterIt() throws Exception {
        UtubotScreenShare.setScreen(UtubotScreenState.FILM);
        UtubotScreenShare.setDetail(new UtubotScreenState.Detail("The Film", "1994", 0, 0));

        UtubotScreenShare.setScreen(UtubotScreenState.OTHER);
        UtubotScreenReporter.Snapshot snapshot = UtubotScreenShare.snapshot();

        assertNotNull(snapshot.extras.detail);
        assertTrue(UtubotScreenState.build(snapshot.screen, snapshot.query, snapshot.focused, snapshot.visible, snapshot.playback,
                1, -1, -1, snapshot.extras).has("detail"));
    }

    @Test
    public void theDetailIsClearedWhenTheAppGoesAway() throws Exception {
        UtubotScreenShare.setScreen(UtubotScreenState.FILM);
        UtubotScreenShare.setDetail(new UtubotScreenState.Detail("The Film", "1994", 0, 0));

        UtubotScreenShare.setAway();

        assertNull(UtubotScreenShare.snapshot().extras.detail);
    }

    @Test
    public void theSearchFilterSurvivesAPlayerRoundTripOnTheSearchScreen() {
        UtubotScreenShare.setScreen(UtubotScreenState.SEARCH);
        UtubotScreenShare.setFilter("Films");

        UtubotScreenShare.setScreen(UtubotScreenState.PLAYER);
        assertNull(UtubotScreenShare.snapshot().extras.filter);

        UtubotScreenShare.setScreen(UtubotScreenState.SEARCH);

        assertEquals("Films", UtubotScreenShare.snapshot().extras.filter);
    }

    @Test
    public void theSearchFilterSurvivesAChannelRoundTripOnTheSearchScreen() {
        UtubotScreenShare.setScreen(UtubotScreenState.SEARCH);
        UtubotScreenShare.setFilter("Films");

        UtubotScreenShare.setScreen(UtubotScreenState.CHANNEL);
        UtubotScreenShare.setScreen(UtubotScreenState.SEARCH);

        assertEquals("Films", UtubotScreenShare.snapshot().extras.filter);
    }

    @Test
    public void theSearchFilterIsClearedWhenAnotherScreenComes() {
        UtubotScreenShare.setScreen(UtubotScreenState.SEARCH);
        UtubotScreenShare.setFilter("Films");

        UtubotScreenShare.setScreen(UtubotScreenState.BROWSE);

        assertNull(UtubotScreenShare.snapshot().extras.filter);
    }

    @Test
    public void theSectionIsClearedWhenTheAppGoesAway() {
        UtubotScreenShare.setScreen(UtubotScreenState.BROWSE);
        UtubotScreenShare.setSection(new UtubotScreenState.Section(28, "Films"));

        UtubotScreenShare.setAway();

        assertNull(UtubotScreenShare.snapshot().extras.section);
    }

    @Test
    public void aQueryTypedBeforeTheSearchScreenIsKeptOnIt() {
        UtubotScreenShare.setScreen(UtubotScreenState.BROWSE);
        UtubotScreenShare.setQuery("lo-fi");

        UtubotScreenShare.setScreen(UtubotScreenState.SEARCH);
        assertEquals("lo-fi", UtubotScreenShare.snapshot().query);
    }
}
