package com.liskovsoft.smartyoutubetv2.common.utubot;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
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
        assertEquals(UtubotScreenState.CHANNEL, snapshot.screen);
    }

    @Test
    public void aFilmPlayingIsRecognised() {
        assertFalse(UtubotScreenShare.isFilmPlaying());

        UtubotFilmPlay film = new UtubotFilmPlay("tt0111161", "movie", "tt0111161", "The Film", null, 0, 0,
                "https://stream.example/a.mkv", "a.mkv", 0, 0);
        UtubotScreenShare.setPlayback(new UtubotScreenState.Playback(null, null, 0, 100, false, film));
        assertTrue(UtubotScreenShare.isFilmPlaying());

        UtubotScreenShare.setPlayback(null);
        assertFalse(UtubotScreenShare.isFilmPlaying());
    }
}
