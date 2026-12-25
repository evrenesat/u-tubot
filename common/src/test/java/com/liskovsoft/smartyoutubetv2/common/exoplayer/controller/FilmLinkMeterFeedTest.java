package com.liskovsoft.smartyoutubetv2.common.exoplayer.controller;

import com.google.android.exoplayer2.C;
import com.google.android.exoplayer2.source.MediaSourceEventListener.MediaLoadData;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmPlay;

import org.junit.Test;

import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

/**
 * Progressive film loads are not fed to the link meter: their speed is the film bitrate, not the link's.
 */
public class FilmLinkMeterFeedTest {
    @Test
    public void aProgressiveFilmLoadIsNotFedToTheLinkMeter() {
        Video film = Video.fromFilm(new UtubotFilmPlay("tt1", "movie", "tt1", "Film", null, 0, 0, "https://h/x", "stream", 0, 1000));

        assertTrue(film.isFilm());
        assertFalse(ExoPlayerController.feedsLinkMeter(film, media(C.DATA_TYPE_MEDIA, C.TRACK_TYPE_DEFAULT)));
        assertFalse(ExoPlayerController.feedsLinkMeter(film, media(C.DATA_TYPE_MEDIA, C.TRACK_TYPE_VIDEO)));
        assertFalse(ExoPlayerController.feedsLinkMeter(film, media(C.DATA_TYPE_MEDIA, C.TRACK_TYPE_AUDIO)));
    }

    @Test
    public void aYouTubeVideoOrAudioLoadIsFed() {
        Video video = new Video();
        video.videoId = "v";

        assertTrue(ExoPlayerController.feedsLinkMeter(video, media(C.DATA_TYPE_MEDIA, C.TRACK_TYPE_VIDEO)));
        assertTrue(ExoPlayerController.feedsLinkMeter(video, media(C.DATA_TYPE_MEDIA, C.TRACK_TYPE_DEFAULT)));
        assertTrue(ExoPlayerController.feedsLinkMeter(video, media(C.DATA_TYPE_MEDIA, C.TRACK_TYPE_AUDIO)));
        assertTrue(ExoPlayerController.feedsLinkMeter(null, media(C.DATA_TYPE_MEDIA, C.TRACK_TYPE_VIDEO)));
        assertFalse("a subtitle is not the link's video", ExoPlayerController.feedsLinkMeter(video, media(C.DATA_TYPE_MEDIA, C.TRACK_TYPE_TEXT)));
        assertFalse("an initialization load has no speed", ExoPlayerController.feedsLinkMeter(video,
                media(C.DATA_TYPE_MEDIA_INITIALIZATION, C.TRACK_TYPE_VIDEO)));
    }

    private static MediaLoadData media(int dataType, int trackType) {
        return new MediaLoadData(dataType, trackType, null, C.SELECTION_REASON_UNKNOWN, null, C.TIME_UNSET, C.TIME_UNSET);
    }
}
