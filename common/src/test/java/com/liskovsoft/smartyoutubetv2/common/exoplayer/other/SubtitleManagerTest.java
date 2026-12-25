package com.liskovsoft.smartyoutubetv2.common.exoplayer.other;

import android.graphics.Bitmap;

import com.google.android.exoplayer2.text.Cue;
import com.google.android.exoplayer2.ui.SubtitleView;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmSubtitleText;

import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import java.util.Arrays;
import java.util.Collections;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertSame;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class SubtitleManagerTest {
    @Before
    public void setUp() {
        UtubotFilmSubtitleText.selectTrack(false, null);
    }

    /**
     * A film's PGS subtitle is a picture without text: it crashed the player (report 35 of #357) and sent the viewer back to the details
     */
    @Test
    public void aPictureCueIsPassedOnWithoutText() {
        SubtitleManager manager = newManager();
        Cue picture = new Cue(Bitmap.createBitmap(2, 2, Bitmap.Config.ARGB_8888), 0.5f, Cue.ANCHOR_TYPE_MIDDLE, 0.9f, Cue.ANCHOR_TYPE_END, 0.2f, 0.1f);
        Cue text = new Cue("Hello");

        List<Cue> result = manager.forceCenterAlignment(Arrays.asList(picture, text));

        assertEquals(2, result.size());
        assertSame(picture, result.get(0));
        assertEquals("Hello", result.get(1).text.toString());
    }

    /**
     * The owner 7 Dec 2026 (UTB-1109): a film whose subtitle track is written in capitals reads in sentence case on the screen, at the
     * same time and place
     */
    @Test
    public void anAllCapsTrackIsShownInSentenceCase() {
        UtubotFilmSubtitleText.selectTrack(true, "en");
        SubtitleManager manager = newManager();
        Cue caps = new Cue("HELLO THERE, FRIEND.");

        List<Cue> shown = manager.toShow(Collections.singletonList(caps));

        assertEquals(1, shown.size());
        assertEquals("Hello there, friend.", shown.get(0).text.toString());
        assertEquals(caps.position, shown.get(0).position, 0f);
        assertEquals(caps.size, shown.get(0).size, 0f);
    }

    @Test
    public void aMixedCaseTrackIsShownAsItIs() {
        UtubotFilmSubtitleText.selectTrack(true, "en");
        SubtitleManager manager = newManager();

        List<Cue> shown = manager.toShow(Collections.singletonList(new Cue("Hello There")));

        assertEquals("Hello There", shown.get(0).text.toString());
    }

    @Test
    public void theSwitchOffShowsTheCapitalsAsTheyAre() {
        UtubotFilmSubtitleText.selectTrack(false, "en");
        SubtitleManager manager = newManager();

        List<Cue> shown = manager.toShow(Collections.singletonList(new Cue("HELLO THERE, FRIEND.")));

        assertEquals("HELLO THERE, FRIEND.", shown.get(0).text.toString());
    }

    @Test
    public void aPictureCueStaysAPictureWhenTheCaseIsOn() {
        UtubotFilmSubtitleText.selectTrack(true, "en");
        SubtitleManager manager = newManager();
        Cue picture = new Cue(Bitmap.createBitmap(2, 2, Bitmap.Config.ARGB_8888), 0.5f, Cue.ANCHOR_TYPE_MIDDLE, 0.9f, Cue.ANCHOR_TYPE_END, 0.2f, 0.1f);

        List<Cue> shown = manager.toShow(Collections.singletonList(picture));

        assertEquals(1, shown.size());
        assertSame(picture, shown.get(0));
    }

    private SubtitleManager newManager() {
        return new SubtitleManager(new SubtitleView(RuntimeEnvironment.getApplication()));
    }
}