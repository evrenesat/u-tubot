package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.graphics.Bitmap;

import com.google.android.exoplayer2.text.Cue;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import java.util.Arrays;
import java.util.Collections;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertSame;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotFilmSubtitleTextTest {
    @Test
    public void theDisplayReaderGivesTheSameCuesAsTheSharedRule() {
        UtubotFilmSubtitleText.selectTrack(true, "en");
        UtubotFilmSubtitleText.Reader reader = UtubotFilmSubtitleText.reader(null);

        List<Cue> out = reader.cues(Arrays.asList(new Cue("HELLO THERE, I'M HERE."), new Cue("Mixed Case Words here")));

        assertEquals("Hello there, I'm here.", out.get(0).text.toString());
        assertEquals("Mixed Case Words here", out.get(1).text.toString());
    }

    @Test
    public void aStreamedTieJudgesEachCapsCueAlone() {
        UtubotFilmSubtitleText.selectTrack(true, "en");
        UtubotFilmSubtitleText.Reader reader = UtubotFilmSubtitleText.reader(null);

        assertEquals("How are you doing today?", reader.cues(Collections.singletonList(new Cue("How are you doing today?"))).get(0).text.toString());
        assertEquals("Hello there, friend.", reader.cues(Collections.singletonList(new Cue("HELLO THERE, FRIEND."))).get(0).text.toString());
    }

    @Test
    public void aCasedCueKeepsItsPlaceAndSize() {
        UtubotFilmSubtitleText.selectTrack(true, "en");
        UtubotFilmSubtitleText.Reader reader = UtubotFilmSubtitleText.reader(null);
        Cue cue = new Cue("HELLO THERE, FRIEND.", null, 0.2f, Cue.LINE_TYPE_FRACTION, Cue.ANCHOR_TYPE_START, 0.3f, Cue.ANCHOR_TYPE_START,
                0.5f);

        Cue out = reader.cues(Collections.singletonList(cue)).get(0);

        assertEquals("Hello there, friend.", out.text.toString());
        assertEquals(cue.line, out.line, 0f);
        assertEquals(cue.position, out.position, 0f);
        assertEquals(cue.size, out.size, 0f);
        assertEquals(cue.positionAnchor, out.positionAnchor);
        assertEquals(cue.lineAnchor, out.lineAnchor);
    }

    @Test
    public void theSwitchChangedDuringPlaybackAppliesAtOnce() {
        UtubotFilmSubtitleText.selectTrack(true, "en");
        UtubotFilmSubtitleText.setEnabled(false);
        UtubotFilmSubtitleText.Reader off = UtubotFilmSubtitleText.reader(null);

        assertEquals("HELLO THERE, FRIEND.", off.cues(Collections.singletonList(new Cue("HELLO THERE, FRIEND."))).get(0).text.toString());

        UtubotFilmSubtitleText.setEnabled(true);

        assertEquals("Hello there, friend.", UtubotFilmSubtitleText.reader(off).cues(
                Collections.singletonList(new Cue("HELLO THERE, FRIEND."))).get(0).text.toString());
    }

    @Test
    public void theDisplayIsUntouchedWhenTheSwitchIsOff() {
        UtubotFilmSubtitleText.selectTrack(false, "en");
        UtubotFilmSubtitleText.Reader reader = UtubotFilmSubtitleText.reader(null);

        List<Cue> cues = Collections.singletonList(new Cue("HELLO THERE, FRIEND."));

        assertEquals("HELLO THERE, FRIEND.", reader.cues(cues).get(0).text.toString());
    }

    @Test
    public void aStoredCueIsNormalisedTheSameWayAsTheDisplayedOne() {
        UtubotFilmSubtitleText.selectTrack(true, "en");
        UtubotFilmSubtitleText.Reader captions = UtubotFilmSubtitleText.reader(null);

        assertEquals("Sarah is here.", captions.text("SARAH IS HERE."));
    }

    @Test
    public void aPictureCueIsReturnedAsTheSameObject() {
        UtubotFilmSubtitleText.selectTrack(true, "en");
        UtubotFilmSubtitleText.Reader reader = UtubotFilmSubtitleText.reader(null);
        Cue picture = new Cue(Bitmap.createBitmap(2, 2, Bitmap.Config.ARGB_8888), 0.5f, Cue.ANCHOR_TYPE_MIDDLE, 0.9f, Cue.ANCHOR_TYPE_END,
                0.2f, 0.1f);

        List<Cue> out = reader.cues(Collections.singletonList(picture));

        assertEquals(1, out.size());
        assertSame(picture, out.get(0));
    }

    @Test
    public void aNullCueListIsReturnedAsNull() {
        UtubotFilmSubtitleText.selectTrack(true, "en");
        UtubotFilmSubtitleText.Reader reader = UtubotFilmSubtitleText.reader(null);

        assertNull(reader.cues(null));
    }
}