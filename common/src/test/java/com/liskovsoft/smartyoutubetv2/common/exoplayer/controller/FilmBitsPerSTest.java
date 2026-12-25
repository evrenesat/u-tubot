package com.liskovsoft.smartyoutubetv2.common.exoplayer.controller;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmPlay;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import static org.junit.Assert.assertEquals;

/**
 * The bitrate a film is read ahead by (see FilmBufferPlan): 0 for a video that is not a film (the YouTube path keeps the player's own
 * buffer and start rule), for a film the addon gave no size, and for a running time that rounds to no whole second, so no division by
 * zero can happen.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class FilmBitsPerSTest {
    @Test
    public void aFilmWithARunningTimeUnderOneSecondGetsNoBitrate() {
        UtubotFilmPlay film = new UtubotFilmPlay("tt0000001", "movie", "tt0000001", "The Film", null, 0, 0, "https://h/film.mkv",
                "Film 1080p", 0, 8_000_000);
        film.setReleaseDurationMs(500);

        assertEquals(0, ExoPlayerController.filmBitsPerS(Video.fromFilm(film)));
    }

    @Test
    public void aFilmWithNoSizeGetsNoBitrate() {
        UtubotFilmPlay film = new UtubotFilmPlay("tt0000001", "movie", "tt0000001", "The Film", null, 0, 0, "https://h/film.mkv",
                "Film 1080p", 0, 0);
        film.setReleaseDurationMs(7_200_000);

        assertEquals(0, ExoPlayerController.filmBitsPerS(Video.fromFilm(film)));
    }

    @Test
    public void aVideoThatIsNotAFilmGetsNoBitrate() {
        Video video = new Video();
        video.videoId = "Lqig_Ui9Hh0";

        assertEquals(0, ExoPlayerController.filmBitsPerS(video));
        assertEquals(0, ExoPlayerController.filmBitsPerS(null));
    }
}