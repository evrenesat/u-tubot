package com.liskovsoft.smartyoutubetv2.common.exoplayer;

import com.liskovsoft.smartyoutubetv2.common.exoplayer.controller.ExoPlayerController;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import java.io.File;

import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

/**
 * A film's subtitle that is already attached and selected is not attached again: the late track checks (5 s, 20 s) run the same
 * default, and opening the source again at the playing position drops the buffer, which is the stall on the TV.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class FilmSubtitleReattachTest {
    private static final File FILE = new File("utubot_film_subtitles/a.vtt");
    private static final File OTHER_FILE = new File("utubot_film_subtitles/b.vtt");
    private static final String ID = "utubot:film:a";

    @Test
    public void theSameSubtitleSelectedAlready_isNotAttachedAgain() {
        assertTrue(ExoPlayerController.isFilmSubtitleAttached(FILE, ID, FILE, ID, null));
    }

    @Test
    public void theSameSubtitleStillPendingSelection_isAttached() {
        assertFalse(ExoPlayerController.isFilmSubtitleAttached(FILE, ID, FILE, ID, ID));
    }

    @Test
    public void anotherFile_isAttached() {
        assertFalse(ExoPlayerController.isFilmSubtitleAttached(FILE, ID, OTHER_FILE, ID, null));
    }

    @Test
    public void anotherTrack_isAttached() {
        assertFalse(ExoPlayerController.isFilmSubtitleAttached(FILE, ID, FILE, "utubot:film:b", null));
    }

    @Test
    public void nothingAttachedBefore_isAttached() {
        assertFalse(ExoPlayerController.isFilmSubtitleAttached(null, null, FILE, ID, null));
    }

    @Test
    public void offAfterOn_isAttached() {
        assertFalse(ExoPlayerController.isFilmSubtitleAttached(FILE, ID, null, null, null));
    }
}
