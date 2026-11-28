package com.liskovsoft.smartyoutubetv2.common.utubot;

import org.junit.Test;

import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

public class UtubotFilmPlaybackTest {
    @Test
    public void theYouTubeOnlyOptionsAreClassified() {
        assertTrue(UtubotFilmPlayback.isYouTubeOnly("presets"));
        assertTrue(UtubotFilmPlayback.isYouTubeOnly("network-engine"));
        assertTrue(UtubotFilmPlayback.isYouTubeOnly("audio-language"));
    }

    @Test
    public void theFileAndPlaybackOptionsWorkForAFilm() {
        assertFalse(UtubotFilmPlayback.isYouTubeOnly("video-buffer"));
        assertFalse(UtubotFilmPlayback.isYouTubeOnly("audio-delay"));
        assertFalse(UtubotFilmPlayback.isYouTubeOnly("pitch-effect"));
        assertFalse(UtubotFilmPlayback.isYouTubeOnly("sleep-timer"));
        assertFalse(UtubotFilmPlayback.isYouTubeOnly("video-zoom"));
        assertFalse(UtubotFilmPlayback.isYouTubeOnly("video-formats"));
        assertFalse(UtubotFilmPlayback.isYouTubeOnly("audio-formats"));
    }
}
