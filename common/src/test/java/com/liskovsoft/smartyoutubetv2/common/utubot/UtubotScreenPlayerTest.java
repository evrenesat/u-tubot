package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.Playlist;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.controllers.SuggestionsController;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.listener.PlayerEventListener;
import com.liskovsoft.smartyoutubetv2.common.app.views.PlaybackView;

import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import java.lang.reflect.Proxy;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotScreenPlayerTest {
    private long mPositionMs;
    private boolean mPlaying;
    private Video mVideo;
    private UtubotScreenPlayer mController;
    private SuggestionsController mSuggestions;

    @Before
    public void setUp() {
        UtubotSettings.instance(RuntimeEnvironment.getApplication()).setScreenShareEnabled(true);
        Playlist.instance().clear();
        mPositionMs = 0;
        mPlaying = false;
        PlaybackView player = (PlaybackView) Proxy.newProxyInstance(PlaybackView.class.getClassLoader(),
                new Class<?>[]{PlaybackView.class}, (proxy, method, args) -> {
                    switch (method.getName()) {
                        case "getPositionMs":
                            return mPositionMs;
                        case "getDurationMs":
                            return 600_000L;
                        case "isPlaying":
                            return mPlaying;
                        case "getSpeed":
                            return 1.25f;
                        case "getVideo":
                            return mVideo;
                        default:
                            return null;
                    }
                });
        Context context = RuntimeEnvironment.getApplication();

        mController = new UtubotScreenPlayer() {
            @Override
            public PlaybackView getPlayer() {
                return player;
            }

            @Override
            public Video getVideo() {
                return mVideo;
            }

            @Override
            public Context getContext() {
                return context;
            }

            @Override
            protected <T extends PlayerEventListener> T getController(Class<T> clazz) {
                return clazz.isInstance(mSuggestions) ? clazz.cast(mSuggestions) : null;
            }
        };
    }

    private static Video video(String id, String title) {
        Video video = new Video();
        video.videoId = id;
        video.title = title;
        return video;
    }

    @Test
    public void loadingAVideoShowsThePlayerWithItsFacts() {
        mVideo = video("abcdefghijk", "Clip");
        mPlaying = true;
        mController.onVideoLoaded(mVideo);

        UtubotScreenReporter.Snapshot snapshot = UtubotScreenShare.snapshot();
        assertEquals(UtubotScreenState.PLAYER, snapshot.screen);
        assertEquals("abcdefghijk", snapshot.playback.videoId);
        assertEquals("Clip", snapshot.playback.title);
        assertEquals(600, snapshot.playback.durationS, 0.001);
        assertFalse(snapshot.playback.paused);
        assertFalse(UtubotScreenShare.isFilmPlaying());
        assertEquals(1.25, snapshot.playback.speed, 0.0001);
    }

    @Test
    public void pauseAndPlayChangeThePausedState() {
        mVideo = video("abcdefghijk", "Clip");
        mPlaying = true;
        mController.onVideoLoaded(mVideo);

        mPlaying = false;
        mController.onPause();
        assertTrue(UtubotScreenShare.snapshot().playback.paused);

        mPlaying = true;
        mController.onPlay();
        assertFalse(UtubotScreenShare.snapshot().playback.paused);
    }

    @Test
    public void aSeekTakesTheNewPosition() {
        mVideo = video("abcdefghijk", "Clip");
        mController.onVideoLoaded(mVideo);

        mPositionMs = 95_500;
        mController.onSeekEnd();

        assertEquals(95.5, UtubotScreenShare.snapshot().playback.positionS, 0.001);
    }

    @Test
    public void finishingClearsThePlayback() {
        mVideo = video("abcdefghijk", "Clip");
        mController.onVideoLoaded(mVideo);

        mController.onFinish();

        UtubotScreenReporter.Snapshot snapshot = UtubotScreenShare.snapshot();
        assertNull(snapshot.playback);
        assertFalse(UtubotScreenShare.isFilmPlaying());
    }

    @Test
    public void theSnapshotCarriesThePlaylistsNext() {
        Video first = video("abcdefghijk", "Clip");
        Video second = video("zycdefghijk", "Next clip");
        Playlist.instance().add(first);
        Playlist.instance().add(second);
        Playlist.instance().setCurrent(first);
        mVideo = first;
        mPlaying = true;
        mController.onVideoLoaded(mVideo);

        UtubotScreenState.Card next = UtubotScreenShare.snapshot().playback.next;
        assertNotNull(next);
        assertEquals("zycdefghijk", next.videoId);
        assertEquals("Next clip", next.title);
    }

    @Test
    public void theAutoplaySuggestionIsTheReportedNextWhenNothingIsQueued() {
        Video suggestion = video("zycdefghijk", "Suggested clip");
        mSuggestions = new SuggestionsController() {
            @Override
            public Video getNext() {
                return suggestion;
            }
        };
        mVideo = video("abcdefghijk", "Clip");
        mPlaying = true;
        mController.onVideoLoaded(mVideo);

        UtubotScreenState.Card next = UtubotScreenShare.snapshot().playback.next;
        assertNotNull(next);
        assertEquals("zycdefghijk", next.videoId);
        assertEquals("Suggested clip", next.title);
    }

    @Test
    public void theNextIsReadAgainBeforeEachSendSoALateSuggestionArrives() {
        final Video[] suggestion = {null};
        mSuggestions = new SuggestionsController() {
            @Override
            public Video getNext() {
                return suggestion[0];
            }
        };
        mVideo = video("abcdefghijk", "Clip");
        mPlaying = true;
        mController.onVideoLoaded(mVideo);
        assertNull(UtubotScreenShare.snapshot().playback.next);

        suggestion[0] = video("zycdefghijk", "Suggested clip");
        UtubotScreenShare.refreshPlayback();

        UtubotScreenState.Card next = UtubotScreenShare.snapshot().playback.next;
        assertNotNull(next);
        assertEquals("zycdefghijk", next.videoId);
        assertEquals("Suggested clip", next.title);
    }

    @After
    public void tearDown() {
        Playlist.instance().clear();
    }
}
