package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.graphics.Bitmap;

import com.google.android.exoplayer2.text.Cue;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmCaptions.CueEntry;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.VideoMeta;

import org.json.JSONArray;
import org.json.JSONException;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import java.util.Arrays;
import java.util.Collections;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotFilmCaptionsTest {
    private static final String STREAM = "http://127.0.0.1/Big.Buck.Bunny.mkv";

    /** The track of the selected subtitles decides the case, and that state is shared by the whole class */
    @Before
    public void setUp() {
        UtubotFilmSubtitleText.selectTrack(false, null);
    }

    private static UtubotFilmPlay film() {
        return new UtubotFilmPlay("tt0234456", "movie", "tt0234456", "Big Buck Bunny", null, 0, 0, STREAM, "Big.Buck.Bunny.mkv", 0, 1000000L);
    }

    private static CueEntry cue(String text, long startMs) {
        return new CueEntry(new Cue(text), startMs);
    }

    @Test
    public void vttFormatsTheCuesAsWebVttWithTimesFromTheBatchPositions() {
        String vtt = UtubotFilmCaptions.vtt(Arrays.asList(
                cue("First line", 5000),
                cue("Second line", 15000),
                cue("Third line", 25000)));

        assertEquals(
                "WEBVTT\n\n00:00:05.000 --> 00:00:15.000\nFirst line\n\n"
                        + "00:00:15.000 --> 00:00:25.000\nSecond line\n\n"
                        + "00:00:25.000 --> 00:00:28.000\nThird line\n\n",
                vtt);
    }

    @Test
    public void vttDoesNotLetACueRunPastTheNextOrMoreThanItsCap() {
        String vtt = UtubotFilmCaptions.vtt(Arrays.asList(
                cue("close", 1000),
                cue("next", 1300),
                cue("last", 40000)));

        // The first cue's end is clamped to the next cue (1300), the last cue to a default length
        assertTrue(vtt.contains("00:00:01.000 --> 00:00:01.300\nclose\n"));
        assertTrue(vtt.contains("00:00:01.300 --> 00:00:04.300\nnext\n"));
        assertTrue(vtt.contains("00:00:40.000 --> 00:00:43.000\nlast\n"));
    }

    @Test
    public void vttRewritesTheArrowInsideTheTextSoItDoesNotBreakTheBlock() {
        String vtt = UtubotFilmCaptions.vtt(Collections.singletonList(cue("A --> B", 0)));
        assertTrue(vtt.contains("00:00:00.000 --> 00:00:03.000\nA -> B\n"));
        assertFalse(vtt.contains("--> B\n"));
    }

    @Test
    public void subtitlesDoNotFitDetectsTheBackendRefusalAndRejectsTheRest() {
        assertTrue(UtubotFilmCaptions.subtitlesDoNotFit("No subtitle file fits this stream."));
        assertTrue(UtubotFilmCaptions.subtitlesDoNotFit("No subtitles were found for this film in your language or in English."));
        assertTrue(UtubotFilmCaptions.subtitlesDoNotFit("The subtitles do not fit the stream's timing."));

        assertFalse(UtubotFilmCaptions.subtitlesDoNotFit(null));
        assertFalse(UtubotFilmCaptions.subtitlesDoNotFit(""));
        assertFalse(UtubotFilmCaptions.subtitlesDoNotFit("The stream is too long to cut."));
        assertFalse(UtubotFilmCaptions.subtitlesDoNotFit("The audio has no speech."));
    }

    @Test
    public void theSessionKeepsOnlyTheCuesThePlayerRendersAndSkipsEmptyOnes() {
        UtubotFilmCaptions.Session session = new UtubotFilmCaptions.Session(film(), org.robolectric.RuntimeEnvironment.getApplication(), new VideoMeta(), null);

        session.setPosition(5000);
        session.onCues(Arrays.asList(new Cue("  "), new Cue("First")));
        session.setPosition(15000);
        session.onCues(Collections.singletonList(new Cue("Second")));

        assertEquals(2, session.count());
        assertFalse(session.hasCaptions());
    }

    @Test
    public void theSessionKeepsEveryDistinctCueOfABatchAndSkipsRedelivery() {
        UtubotFilmCaptions.Session session = new UtubotFilmCaptions.Session(film(), org.robolectric.RuntimeEnvironment.getApplication(), new VideoMeta(), null);

        session.setPosition(5000);
        session.onCues(Arrays.asList(new Cue("First"), new Cue("Second")));
        session.setPosition(5000);
        session.onCues(Collections.singletonList(new Cue("First")));

        assertEquals(2, session.count());
    }

    /**
     * The owner 7 Dec 2026 (UTB-1109): a film cut built from the TV's own captions and an answer that quotes the subtitles must not
     * carry capitals, so the cues this reader stores are the ones the case rule gives.
     */
    @Test
    public void anAllCapsTrackIsStoredInSentenceCase() {
        UtubotFilmSubtitleText.selectTrack(true, "en");
        UtubotFilmCaptions.Session session = new UtubotFilmCaptions.Session(film(), org.robolectric.RuntimeEnvironment.getApplication(), new VideoMeta(), null);

        session.setPosition(5000);
        session.onCues(Collections.singletonList(new Cue("HELLO THERE, FRIEND.")));

        assertEquals("Hello there, friend.", session.lines().get(0).text);
        assertTrue(session.vtt().contains("Hello there, friend.\n"));
        assertFalse(session.vtt().contains("HELLO"));
    }

    @Test
    public void aMixedCaseTrackIsStoredAsItIs() {
        UtubotFilmSubtitleText.selectTrack(true, "en");
        UtubotFilmCaptions.Session session = new UtubotFilmCaptions.Session(film(), org.robolectric.RuntimeEnvironment.getApplication(), new VideoMeta(), null);

        session.setPosition(5000);
        session.onCues(Collections.singletonList(new Cue("Hello There")));

        assertEquals("Hello There", session.lines().get(0).text);
    }

    @Test
    public void theSwitchOffStoresTheCapitalsAsTheyAre() {
        UtubotFilmSubtitleText.selectTrack(false, "en");
        UtubotFilmCaptions.Session session = new UtubotFilmCaptions.Session(film(), org.robolectric.RuntimeEnvironment.getApplication(), new VideoMeta(), null);

        session.setPosition(5000);
        session.onCues(Collections.singletonList(new Cue("HELLO THERE, FRIEND.")));

        assertEquals("HELLO THERE, FRIEND.", session.lines().get(0).text);
    }

    @Test
    public void aPictureCueIsNotStored() {
        UtubotFilmSubtitleText.selectTrack(true, "en");
        UtubotFilmCaptions.Session session = new UtubotFilmCaptions.Session(film(), org.robolectric.RuntimeEnvironment.getApplication(), new VideoMeta(), null);

        session.setPosition(5000);
        session.onCues(Collections.singletonList(new Cue(Bitmap.createBitmap(2, 2, Bitmap.Config.ARGB_8888), 0.5f,
                Cue.ANCHOR_TYPE_MIDDLE, 0.9f, Cue.ANCHOR_TYPE_END, 0.2f, 0.1f)));

        assertEquals(0, session.count());
        assertTrue(session.lines().isEmpty());
    }

    @Test
    public void theSessionSendsEveryCueOfTheWindowWhenFifteenCuesArriveOverTwentyFiveSeconds() throws JSONException {
        UtubotFilmCaptions.Session session = new UtubotFilmCaptions.Session(film(), org.robolectric.RuntimeEnvironment.getApplication(), new VideoMeta(), null);

        for (int i = 0; i < 15; i++) {
            session.setPosition(i * 1700L);
            session.onCues(Collections.singletonList(new Cue("Line " + i)));
        }

        // Paused at 25 s: the window is [5 s, 30 s]; cues start at 0, 1.7, ... 23.8 s, so 3..14 are in it
        JSONArray near = UtubotScreenState.subtitlesNear(session.lines(), 25.0);
        assertEquals(12, near.length());
        assertEquals("Line 3", near.getJSONObject(0).getString("text"));
        assertEquals(5.1, near.getJSONObject(0).getDouble("t_s"), 1e-9);
        assertEquals("Line 14", near.getJSONObject(11).getString("text"));
    }

    @Test
    public void theSessionKeepsSeveralCuesOfOneBatchForTheWindow() throws JSONException {
        UtubotFilmCaptions.Session session = new UtubotFilmCaptions.Session(film(), org.robolectric.RuntimeEnvironment.getApplication(), new VideoMeta(), null);

        session.setPosition(24000);
        session.onCues(Arrays.asList(new Cue("<v JOHN>Speaker line</v>"), new Cue("Two in one batch")));

        JSONArray near = UtubotScreenState.subtitlesNear(session.lines(), 25.0);
        assertEquals(2, near.length());
        assertEquals("JOHN: Speaker line", near.getJSONObject(0).getString("text"));
    }

    @Test
    public void theSessionHasCaptionsOnceEnoughCuesHaveArrived() {
        UtubotFilmCaptions.Session session = new UtubotFilmCaptions.Session(film(), org.robolectric.RuntimeEnvironment.getApplication(), new VideoMeta(), null);

        for (int i = 0; i < 5; i++) {
            session.setPosition((long) i * 10000);
            session.onCues(Collections.singletonList(new Cue("Line " + i)));
        }

        assertTrue(session.hasCaptions());
        assertTrue(session.vtt().startsWith("WEBVTT\n\n"));
    }

    @Test
    public void aRefusalBeforePlaybackIsKeptUntilTheReaderIsCreated() {
        UtubotFilmPlay film = film();

        // The cut is refused on the details screen, before the film plays and the reader exists
        UtubotFilmCaptions.onFilmCutNeedsCaptions(film, "preset-1");
        UtubotFilmCaptions.Session session = UtubotFilmCaptions.getOrCreate(film, org.robolectric.RuntimeEnvironment.getApplication(), new VideoMeta());

        assertTrue(session.needsCaptions());
        assertEquals("preset-1", session.presetId());
    }
}
