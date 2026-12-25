package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.app.Application;
import android.content.Context;

import com.google.android.exoplayer2.Format;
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
    private static final String VOB_SUB = "application/vobsub";

    private final Context mContext = RuntimeEnvironment.getApplication();

    /** A stream with three embedded tracks: SRT, ASS and PGS (image, but the player's decoders draw it) */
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
        assertFalse(lines.get(2).unsupported);
        assertTrue(lines.get(2).title, lines.get(2).title.startsWith("Turkish - PGS")); // drawn by the player's decoders (UTB-2266)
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
        assertEquals("text 4, image 1", UtubotFilmTracks.summary(tracks));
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
    public void theRememberedLanguageResolvesToATrackThePlayerDrawsAndAForcedTrackIsNotPreferred() {
        List<Track> tracks = new ArrayList<>();
        tracks.add(new Track("forced", "eng", SRT, true, false, ""));
        tracks.add(new Track("full", "eng", SRT, false, false, ""));
        tracks.add(new Track("pgs", "tur", PGS, false, false, ""));
        tracks.add(new Track("vobsub", "de", VOB_SUB, false, false, ""));

        assertEquals("full", UtubotFilmTracks.rememberedTrack(tracks, "en").id);
        assertEquals("pgs", UtubotFilmTracks.rememberedTrack(tracks, "tr").id); // PGS is drawn by the player's decoders (UTB-2266)
        assertNull(UtubotFilmTracks.rememberedTrack(tracks, "de")); // VobSub has no decoder: no track to remember
        assertNull(UtubotFilmTracks.rememberedTrack(tracks, ""));
    }

    /** Only the picture track the player cannot draw (VobSub) is marked unsupported; a PGS line carries its codec like any text track */
    @Test
    public void onlyThePictureTrackThePlayerCannotDrawIsMarkedUnsupported() {
        List<Track> tracks = new ArrayList<>();
        tracks.add(new Track("p", "eng", PGS, false, false, ""));
        tracks.add(new Track("v", "tur", VOB_SUB, false, false, ""));

        List<Line> lines = UtubotFilmTracks.embeddedLines(tracks, "tr");

        assertEquals("v", lines.get(0).id); // the viewer's language first
        assertTrue(lines.get(0).unsupported);
        assertTrue(lines.get(0).title, lines.get(0).title.contains("image subtitles (not supported)"));
        assertEquals("p", lines.get(1).id);
        assertFalse(lines.get(1).unsupported);
        assertTrue(lines.get(1).title, lines.get(1).title.startsWith("English - PGS"));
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
    public void theImageMarkIsReadFromTheTrackFormat() {
        assertTrue(UtubotFilmTracks.isImageFormat(Format.createImageSampleFormat("4", PGS, null, Format.NO_VALUE, 0, null, "tur", null)));
        assertFalse(UtubotFilmTracks.isImageFormat(Format.createTextSampleFormat("2", SRT, 0, "eng")));
        assertFalse(UtubotFilmTracks.isImageFormat(null));
    }

    /** The refusal is the player's own answer on drawing the track, not its MIME: PGS and DVB are drawn, VobSub has no decoder (UTB-2266) */
    @Test
    public void onlyThePictureTracksThePlayerCannotDrawAreUndrawable() {
        assertFalse(UtubotFilmTracks.isUndrawable(Format.createImageSampleFormat("4", PGS, null, Format.NO_VALUE, 0, null, "tur", null)));
        assertFalse(UtubotFilmTracks.isUndrawable(Format.createImageSampleFormat("5", "application/dvbsubs", null, Format.NO_VALUE, 0, null, "tur", null)));
        assertTrue(UtubotFilmTracks.isUndrawable(Format.createImageSampleFormat("6", "application/vobsub", null, Format.NO_VALUE, 0, null, "tur", null)));
        assertFalse(UtubotFilmTracks.isUndrawable(Format.createTextSampleFormat("2", SRT, 0, "eng")));
        assertFalse(UtubotFilmTracks.isUndrawable(null));

        // The same answer for a track that carries only its MIME type (the listing's pure data)
        assertFalse(UtubotFilmTracks.isUndrawableMime(PGS));
        assertFalse(UtubotFilmTracks.isUndrawableMime("application/dvbsubs"));
        assertTrue(UtubotFilmTracks.isUndrawableMime(VOB_SUB));
        assertFalse(UtubotFilmTracks.isUndrawableMime(SRT));
        assertFalse(UtubotFilmTracks.isUndrawableMime(null));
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
        assertEquals("en", new UtubotFilmSubtitlePrefs(mContext).openPlan("tt0111161:0:0", "tt0111161", "").language); // no entry of its own: the default
    }

    @Test
    public void aTitleChoiceOffDoesNotChangeTheDefaultAndTheDocumentRoundTrips() {
        UtubotFilmSubtitlePrefs prefs = new UtubotFilmSubtitlePrefs(mContext);
        prefs.setDefault(new UtubotFilmSubtitlePrefs.Entry(true, "de", null));
        prefs.setTitle("tt1:1:1", new UtubotFilmSubtitlePrefs.Entry(false, "", null));

        assertFalse(prefs.titleEntry("tt1:1:1").on);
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
    public void theSettingsLanguageIsUsedUntilTheViewerChoosesOneAndASeriesChoiceCarriesToItsEpisodes() {
        UtubotFilmSubtitlePrefs prefs = new UtubotFilmSubtitlePrefs(mContext);

        assertEquals("tr", UtubotFilmSubtitlePrefs.plan(prefs.defaultEntry(), "tur").language);
        assertEquals("en", UtubotFilmSubtitlePrefs.plan(prefs.defaultEntry(), "").language);

        prefs.setDefault(new UtubotFilmSubtitlePrefs.Entry(true, "de", null));
        assertEquals("de", UtubotFilmSubtitlePrefs.plan(prefs.defaultEntry(), "tur").language);

        prefs.setTitle("tt1", new UtubotFilmSubtitlePrefs.Entry(true, "tr", null));
        assertEquals("tr", prefs.openPlan("tt1:1:4", "tt1", "").language); // the episode takes its series' language
        assertEquals("de", prefs.openPlan("tt2:1:1", "tt2", "").language);
    }

    /** While the account is on, a title's entry picks the language only: its own off does not turn them off (UTB-1319) */
    @Test
    public void theOpenPlanReadsTheLanguageOfTheTitleAndTakesTheOnFromTheAccount() {
        UtubotFilmSubtitlePrefs prefs = new UtubotFilmSubtitlePrefs(mContext);
        prefs.setDefault(new UtubotFilmSubtitlePrefs.Entry(true, "de", null));
        prefs.setTitle("tt1:1:1", new UtubotFilmSubtitlePrefs.Entry(false, "tr", null));

        assertTrue(prefs.openPlan("tt1:1:1", "tt1", "tur").on);
        assertEquals("tr", prefs.openPlan("tt1:1:1", "tt1", "tur").language); // the title's language, its off read as a language only
        assertEquals("de", prefs.openPlan("tt2:1:1", "tt2", "tur").language); // no entry of its own: the account default's language
    }

    @Test
    public void aDocumentPulledFromTheServerWithNoLanguageOfItsOwnUsesTheViewersLanguage() {
        UtubotFilmSubtitlePrefs prefs = new UtubotFilmSubtitlePrefs(mContext);
        prefs.replaceWith("{\"default\":{\"on\":true,\"lang\":\"\",\"last\":null},\"titles\":{}}");

        assertEquals("", prefs.defaultEntry().lang);
        assertEquals("tr", UtubotFilmSubtitlePrefs.plan(prefs.defaultEntry(), "tur").language);
        assertNull(prefs.titleEntry("tt1")); // no choice of its own: the account default applies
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
}
