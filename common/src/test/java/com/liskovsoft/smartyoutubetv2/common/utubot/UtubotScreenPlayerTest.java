package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.views.PlaybackView;

import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import java.lang.reflect.Proxy;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotScreenPlayerTest {
    private long mPositionMs;
    private boolean mPlaying;
    private Video mVideo;
    private UtubotScreenPlayer mController;

    @Before
    public void setUp() {
        UtubotSettings.instance(RuntimeEnvironment.getApplication()).setScreenShareEnabled(true);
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
}
