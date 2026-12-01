package com.liskovsoft.smartyoutubetv2.common.utubot;

import com.google.android.exoplayer2.text.Cue;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmCaptions.CueEntry;

import org.junit.Test;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotFilmCaptionsTest {
    private static final String STREAM = "http://127.0.0.1/Big.Buck.Bunny.mkv";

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
        UtubotFilmCaptions.Session session = new UtubotFilmCaptions.Session(film(), org.robolectric.RuntimeEnvironment.getApplication(), new VideoMeta());

        session.setPosition(5000);
        session.onCues(Arrays.asList(new Cue("  "), new Cue("First")));
        session.setPosition(15000);
        session.onCues(Collections.singletonList(new Cue("Second")));

        assertEquals(2, session.count());
        assertFalse(session.hasCaptions());
    }

    @Test
    public void theSessionKeepsOneCuePerBatchPosition() {
        UtubotFilmCaptions.Session session = new UtubotFilmCaptions.Session(film(), org.robolectric.RuntimeEnvironment.getApplication(), new VideoMeta());

        session.setPosition(5000);
        session.onCues(Collections.singletonList(new Cue("First")));
        session.setPosition(5000);
        session.onCues(Collections.singletonList(new Cue("Again")));

        assertEquals(1, session.count());
    }

    @Test
    public void theSessionHasCaptionsOnceEnoughCuesHaveArrived() {
        UtubotFilmCaptions.Session session = new UtubotFilmCaptions.Session(film(), org.robolectric.RuntimeEnvironment.getApplication(), new VideoMeta());
        List<Cue> cues = new ArrayList<>();

        for (int i = 0; i < 5; i++) {
            session.setPosition((long) i * 10000);
            cues.add(new Cue("Line " + i));
        }
        session.onCues(cues);

        assertTrue(session.hasCaptions());
        assertTrue(session.vtt().startsWith("WEBVTT\n\n"));
    }
}
