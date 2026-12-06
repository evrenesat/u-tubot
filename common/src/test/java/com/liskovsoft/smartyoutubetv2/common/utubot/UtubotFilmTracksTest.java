package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.app.Application;
import android.content.Context;

import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmTracks.Line;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmTracks.Track;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import java.util.ArrayList;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 33, application = Application.class)
public class UtubotFilmTracksTest {
    private static final String SRT = "application/x-subrip";
    private static final String ASS = "text/x-ssa";
    private static final String PGS = "application/pgs";

    private final Context mContext = RuntimeEnvironment.getApplication();

    /** A stream with three embedded tracks: SRT, ASS and PGS (image, not drawable) */
    private static List<Track> threeTracks() {
        List<Track> tracks = new ArrayList<>();
        tracks.add(new Track("0:2", "eng", SRT, false, false, "English"));
        tracks.add(new Track("0:3", "eng", ASS, false, false, "Signs"));
        tracks.add(new Track("0:4", "tur", PGS, false, false, ""));

        return tracks;
    }

    @Test
    public void allThreeEmbeddedTracksAreListedWithTheirLanguageAndCodec() {
        List<Line> lines = UtubotFilmTracks.embeddedLines(threeTracks(), "en");

        assertEquals(3, lines.size());
        assertTrue(lines.get(0).title, lines.get(0).title.startsWith("English - SRT"));
        assertTrue(lines.get(1).title, lines.get(1).title.startsWith("English - ASS/SSA"));
        assertEquals("0:4", lines.get(2).id);
        assertTrue(lines.get(2).unsupported);
        assertTrue(lines.get(2).title, lines.get(2).title.contains("Turkish") && lines.get(2).title.contains("image subtitles (not supported)"));
        assertEquals(UtubotFilmTracks.SOURCE_EMBEDDED, lines.get(0).source);
    }

    @Test
    public void tracksArrivingLateAreAddedToTheSameListing() {
        List<Track> tracks = threeTracks();
        // MKV announces two more tracks after the first read: a forced English one and an SDH one
        tracks.add(new Track("0:5", "eng", SRT, true, false, "Forced"));
        tracks.add(new Track("0:6", "eng", SRT, false, true, "SDH"));

        List<Line> lines = UtubotFilmTracks.embeddedLines(tracks, "en");

        assertEquals(5, lines.size());
        assertTrue(contains(lines, "(forced)"));
        assertTrue(contains(lines, "(SDH)"));
        assertEquals("embedded 5, unsupported 1", UtubotFilmTracks.summary(tracks));
    }

    @Test
    public void theViewersLanguageComesFirstThenEnglish() {
        List<Track> tracks = new ArrayList<>();
        tracks.add(new Track("a", "fre", SRT, false, false, ""));
        tracks.add(new Track("b", "eng", SRT, false, false, ""));
        tracks.add(new Track("c", "tur", SRT, false, false, ""));

        List<Line> lines = UtubotFilmTracks.embeddedLines(tracks, "tr");

        assertEquals("c", lines.get(0).id);
        assertEquals("b", lines.get(1).id);
        assertEquals("a", lines.get(2).id);
    }

    @Test
    public void theRememberedLanguageResolvesToItsFullTextTrackNotItsForcedOne() {
        List<Track> tracks = new ArrayList<>();
        tracks.add(new Track("forced", "eng", SRT, true, false, ""));
        tracks.add(new Track("full", "eng", SRT, false, false, ""));

        assertEquals("full", UtubotFilmTracks.rememberedTrack(tracks, "en").id);
        assertEquals("full", UtubotFilmTracks.rememberedTrack(tracks, "eng").id);
        assertNull(UtubotFilmTracks.rememberedTrack(tracks, ""));
    }

    @Test
    public void aCzechViewerGetsTheFullCzechTrackWhenTheFileListsTheForcedOneFirst() {
        List<Track> tracks = new ArrayList<>();
        tracks.add(new Track("cz-forced", "cze", SRT, true, false, "Čeština[Forced]"));
        tracks.add(new Track("cz", "cze", SRT, false, false, "Čeština"));
        tracks.add(new Track("en", "eng", SRT, false, false, "English [CC]"));

        assertEquals("cz", UtubotFilmTracks.rememberedTrack(tracks, "cs").id);
        assertEquals("cz", UtubotFilmTracks.rememberedTrack(tracks, "cze").id);
        assertEquals("en", UtubotFilmTracks.rememberedTrack(tracks, "en").id);
    }

    @Test
    public void aForcedTrackIsTakenOnlyWhenNothingElseIsInThatLanguageAndAnSdhOneComesBeforeIt() {
        List<Track> onlyForced = new ArrayList<>();
        onlyForced.add(new Track("forced", "tur", SRT, true, false, ""));
        assertEquals("forced", UtubotFilmTracks.rememberedTrack(onlyForced, "tr").id);

        List<Track> withSdh = new ArrayList<>();
        withSdh.add(new Track("forced", "eng", SRT, true, false, ""));
        withSdh.add(new Track("sdh", "eng", SRT, false, true, ""));
        assertEquals("sdh", UtubotFilmTracks.rememberedTrack(withSdh, "en").id);
    }

    @Test
    public void anImageTrackIsNeverTheRememberedPick() {
        List<Track> tracks = new ArrayList<>();
        tracks.add(new Track("pgs", "eng", PGS, false, false, ""));

        assertNull(UtubotFilmTracks.rememberedTrack(tracks, "en"));
    }

    @Test
    public void theFullTrackOfALanguageIsListedBeforeItsForcedOneAndAnImageTrackSaysSo() {
        List<Track> tracks = new ArrayList<>();
        tracks.add(new Track("forced", "cze", SRT, true, false, ""));
        tracks.add(new Track("pgs", "eng", PGS, false, false, ""));
        tracks.add(new Track("full", "cze", SRT, false, false, ""));

        List<Line> lines = UtubotFilmTracks.embeddedLines(tracks, "cs");

        assertEquals("full", lines.get(0).id);
        assertEquals("forced", lines.get(1).id);
        assertTrue(lines.get(1).title, lines.get(1).title.startsWith("Czech (forced) - SRT"));
        assertTrue(lines.get(2).unsupported);
        assertEquals("pgs", lines.get(2).id);
        assertEquals("embedded 3, unsupported 1", UtubotFilmTracks.summary(tracks));
    }

    @Test
    public void aCodecNameAndAnImageMarkAreRecognised() {
        assertEquals("SRT", UtubotFilmTracks.codecName(SRT));
        assertEquals("ASS/SSA", UtubotFilmTracks.codecName(ASS));
        assertEquals("WebVTT", UtubotFilmTracks.codecName("text/vtt"));
        assertTrue(UtubotFilmTracks.isImage(PGS));
        assertFalse(UtubotFilmTracks.isImage(SRT));
    }

    @Test
    public void thePreferenceRoundTripKeepsTheSeriesDefaultAndTheLanguage() {
        UtubotFilmSubtitlePrefs prefs = new UtubotFilmSubtitlePrefs(mContext);
        prefs.setDefault(new UtubotFilmSubtitlePrefs.Entry(true, "en", null));

        UtubotFilmSubtitlePrefs.Entry episode = new UtubotFilmSubtitlePrefs.Entry(true, "tr",
                new UtubotFilmSubtitlePrefs.Last(UtubotFilmTracks.SOURCE_ADDON, "tr", "GROUP"));
        prefs.setTitle("tt0118480:1:22", episode);

        UtubotFilmSubtitlePrefs.Entry back = new UtubotFilmSubtitlePrefs(mContext).titleEntry("tt0118480:1:22");

        assertNotNull(back);
        assertTrue(back.on);
        assertEquals("tr", back.lang);
        assertEquals(UtubotFilmTracks.SOURCE_ADDON, back.last.kind);
        assertEquals("GROUP", back.last.release);
        assertEquals("en", new UtubotFilmSubtitlePrefs(mContext).defaultEntry().lang);
        assertTrue(new UtubotFilmSubtitlePrefs(mContext).effective("tt0111161:0:0").on);
    }

    @Test
    public void aTitleChoiceOffDoesNotChangeTheDefaultAndTheDocumentRoundTrips() {
        UtubotFilmSubtitlePrefs prefs = new UtubotFilmSubtitlePrefs(mContext);
        prefs.setDefault(new UtubotFilmSubtitlePrefs.Entry(true, "de", null));
        prefs.setTitle("tt1:1:1", new UtubotFilmSubtitlePrefs.Entry(false, "", null));

        assertFalse(prefs.effective("tt1:1:1").on);
        assertTrue(prefs.defaultEntry().on);

        String json = prefs.toJson();
        UtubotFilmSubtitlePrefs other = new UtubotFilmSubtitlePrefs(RuntimeEnvironment.getApplication());
        other.replaceWith(json);

        assertFalse(other.titleEntry("tt1:1:1").on);
        assertEquals("de", other.defaultEntry().lang);
    }

    @Test
    public void subtitlesComeOnInTheRememberedLanguageAtOpenAndStayOffWhenTurnedOff() {
        UtubotFilmSubtitlePrefs.Plan fresh = UtubotFilmSubtitlePrefs.plan(new UtubotFilmSubtitlePrefs.Entry(true, "", null));
        assertTrue(fresh.on);
        assertEquals("en", fresh.language);
        assertEquals(UtubotFilmTracks.SOURCE_EMBEDDED, fresh.source);

        UtubotFilmSubtitlePrefs.Plan series = UtubotFilmSubtitlePrefs.plan(new UtubotFilmSubtitlePrefs.Entry(true, "tr",
                new UtubotFilmSubtitlePrefs.Last(UtubotFilmTracks.SOURCE_ADDON, "tr", "GROUP")));
        assertEquals("tr", series.language);
        assertEquals(UtubotFilmTracks.SOURCE_ADDON, series.source);

        assertFalse(UtubotFilmSubtitlePrefs.plan(new UtubotFilmSubtitlePrefs.Entry(false, "tr", null)).on);
    }

    @Test
    public void theSubtitlesMenuEntryHasItsOwnWording() {
        assertEquals("Subtitles", mContext.getString(R.string.utubot_films_subtitles_menu));
        assertEquals("Request subtitles", mContext.getString(R.string.utubot_films_subtitles_request));
        assertEquals("Found 3 subtitles from the internet", String.format(mContext.getString(R.string.utubot_films_subtitles_request_found), 3));
        assertEquals("None found: the subtitle service has none for this release", mContext.getString(R.string.utubot_films_subtitles_request_none));
    }

    private static boolean contains(List<Line> lines, String text) {
        for (Line line : lines) {
            if (line.title.contains(text)) {
                return true;
            }
        }

        return false;
    }

    @Test
    public void aLateCheckKeepsTheStoredTrackWhenItAppearsAfterTheOthers() {
        List<Track> tracks = new ArrayList<>();
        tracks.add(new Track("3", "cze", SRT, true, false, "Čeština[Forced]"));
        tracks.add(new Track("4", "cze", SRT, false, false, "Čeština"));

        assertEquals("3", UtubotFilmTracks.lateTrack(tracks, "3", "cs").id);
        assertEquals("4", UtubotFilmTracks.lateTrack(tracks, "9", "cs").id);
        assertEquals("4", UtubotFilmTracks.rememberedTrack(tracks, "cs").id);
    }

    @Test
    public void aLateCheckTakesTheRememberedLanguageOnlyWhenTheStoredTrackIsGone() {
        List<Track> tracks = new ArrayList<>();
        tracks.add(new Track("forced", "cze", SRT, true, false, "Čeština[Forced]"));
        tracks.add(new Track("cz", "cze", SRT, false, false, "Čeština"));

        assertEquals("cz", UtubotFilmTracks.lateTrack(tracks, "9", "cs").id);
        assertNull(UtubotFilmTracks.lateTrack(new ArrayList<Track>(), "3", "cs"));
    }
}
