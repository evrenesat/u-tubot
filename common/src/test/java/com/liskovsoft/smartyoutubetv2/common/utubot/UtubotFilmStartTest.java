package com.liskovsoft.smartyoutubetv2.common.utubot;

import org.junit.After;
import org.junit.Before;
import org.junit.Test;

import java.util.ArrayList;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

/**
 * The startup of a film is read off one line per phase, each with the milliseconds since its source was opened (UTB-1654): a second
 * prepare is a dropped buffer, and the pause the viewer sees is a gap after the first frame. The lines are the deliverable, so their
 * shape is pinned here with a clock that moves when the test says.
 */
public class UtubotFilmStartTest {
    private final List<String> mLines = new ArrayList<>();
    private long mNow;

    @Before
    public void setUp() {
        mNow = 1_000;
        UtubotFilmStart.useForTesting(() -> mNow, mLines::add);
    }

    @After
    public void tearDown() {
        UtubotFilmStart.useForTesting(null, null);
    }

    @Test
    public void everyPhase_isALineWithTheMillisecondsSinceTheSourceWasOpened() {
        UtubotFilmStart.begin("film");
        mNow += 120;
        UtubotFilmStart.phase(UtubotFilmStart.PHASE_PREPARE, "ExtractorsRenderer");
        mNow += 780;
        UtubotFilmStart.phase(UtubotFilmStart.PHASE_FIRST_FRAME);
        mNow += 1_500;
        UtubotFilmStart.subtitle(true, "en");
        mNow += 120;
        UtubotFilmStart.gapStarted();
        mNow += 1_200;
        UtubotFilmStart.gapEnded();
        mNow += 40;
        UtubotFilmStart.phase(UtubotFilmStart.PHASE_PLAYING, "at 2_500 ms");
        UtubotFilmStart.summary();

        assertEquals(List.of(
                "begin film",
                "prepare +120 ms (+120) ExtractorsRenderer",
                "first frame +900 ms (+780)",
                "subtitle attach +2400 ms (+1500) reopened en",
                "gap +3720 ms (+1320) 1200 ms after the first frame",
                "playing +3760 ms (+40) at 2_500 ms",
                "end prepare 120 ms, first frame 900 ms, subtitle 2400 ms reopened, gaps 1200 ms"), mLines);
    }

    /** The subtitle its first source carried is a selection: no buffer is dropped and the start has no gap */
    @Test
    public void aSubtitleCarriedByTheFirstSource_isNotAReopen() {
        UtubotFilmStart.begin("series S01E02");
        mNow += 300;
        UtubotFilmStart.phase(UtubotFilmStart.PHASE_PREPARE, "MergingMediaSource with a subtitle");
        UtubotFilmStart.carriedSubtitle(true);
        mNow += 400;
        UtubotFilmStart.phase(UtubotFilmStart.PHASE_FIRST_FRAME);
        mNow += 900;
        UtubotFilmStart.subtitle(false, "en");
        UtubotFilmStart.summary();

        assertEquals(List.of(
                "begin series S01E02",
                "prepare +300 ms (+300) MergingMediaSource with a subtitle",
                "first frame +700 ms (+400)",
                "subtitle attach +1600 ms (+900) selected en",
                "end prepare 300 ms, first frame 700 ms, subtitle 1600 ms no re-open carried by the first source, gaps 0 ms"), mLines);
    }

    /** A buffering before the first frame is the start, not the pause: the line says which of the two it is */
    @Test
    public void aBufferingBeforeTheFirstFrame_saysSo() {
        UtubotFilmStart.begin("film");
        mNow += 200;
        UtubotFilmStart.gapStarted();
        mNow += 700;
        UtubotFilmStart.gapEnded();
        UtubotFilmStart.summary();

        assertTrue(mLines.get(1).startsWith("gap +900 ms (+900) 700 ms before the first frame"));
    }

    /** The pause the owner sees is a gap that ends after the first frame, and its line says so */
    @Test
    public void aBufferingAfterTheFirstFrame_saysSo() {
        UtubotFilmStart.begin("film");
        mNow += 500;
        UtubotFilmStart.phase(UtubotFilmStart.PHASE_FIRST_FRAME);
        mNow += 100;
        UtubotFilmStart.gapStarted();
        mNow += 1_000;
        UtubotFilmStart.gapEnded("buffered 2%");
        UtubotFilmStart.summary();

        assertTrue(mLines.get(2).startsWith("gap +1600 ms (+1100) 1000 ms after the first frame buffered 2%"));
        assertTrue(mLines.get(3).endsWith("gaps 1000 ms"));
    }

    /** Nothing of a film that never opened is written: a video's player states must not fill the log */
    @Test
    public void beforeAFilmOpened_nothingIsWritten() {
        UtubotFilmStart.phase(UtubotFilmStart.PHASE_PREPARE);
        UtubotFilmStart.subtitle(true, "en");
        UtubotFilmStart.gapStarted();
        UtubotFilmStart.gapEnded();
        UtubotFilmStart.summary();

        assertTrue(mLines.isEmpty());
    }

    /** A second film closes the first one's lines, so a run of episodes reads as one block per episode */
    @Test
    public void theNextFilm_closesTheOneBefore() {
        UtubotFilmStart.begin("film");
        mNow += 100;
        UtubotFilmStart.phase(UtubotFilmStart.PHASE_PREPARE);
        UtubotFilmStart.begin("series S01E03");

        assertEquals(List.of("begin film", "prepare +100 ms (+100)",
                "end prepare 100 ms, first frame - ms, subtitle - ms no re-open, gaps 0 ms",
                "begin series S01E03"), mLines);
    }

    /** The player renders a first frame again after a surface change: a start has one */
    @Test
    public void theFirstFrameIsWrittenOnce() {
        UtubotFilmStart.begin("film");
        mNow += 400;
        UtubotFilmStart.phase(UtubotFilmStart.PHASE_FIRST_FRAME);
        mNow += 300;
        UtubotFilmStart.phase(UtubotFilmStart.PHASE_FIRST_FRAME);
        UtubotFilmStart.summary();

        assertEquals(1, mLines.stream().filter(line -> line.startsWith("first frame")).count());
        assertTrue(mLines.get(2).startsWith("end prepare - ms, first frame 400 ms"));
    }

    @Test
    public void theLineNamesTheFilmAndNothingElse() {
        UtubotFilmPlay film = new UtubotFilmPlay("tt0111161", "movie", "tt0111161", "The Film", null, 0, 0, "https://h/f.mkv", "Film", 0, 0);
        UtubotFilmPlay episode = new UtubotFilmPlay("tt0111161:1:2", "series", "tt0111161", "The Film", null, 1, 2,
                "https://h/e.mkv", "Film", 0, 0);

        assertEquals("film", UtubotFilmStart.describe(film));
        assertEquals("series S01E02", UtubotFilmStart.describe(episode));
        assertNull(UtubotFilmStart.describe(null));
    }
}