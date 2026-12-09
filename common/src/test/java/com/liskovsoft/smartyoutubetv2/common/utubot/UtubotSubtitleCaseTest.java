package com.liskovsoft.smartyoutubetv2.common.utubot;

import com.google.android.exoplayer2.text.Cue;

import org.json.JSONArray;
import org.json.JSONObject;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import java.io.File;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotSubtitleCaseTest {
    private static JSONObject vectors() throws Exception {
        File file = new File("../ai/subtitle_case_vectors.json");

        if (!file.exists()) {
            file = new File("ai/subtitle_case_vectors.json");
        }

        return new JSONObject(new String(Files.readAllBytes(file.toPath()), StandardCharsets.UTF_8));
    }

    private static Map<String, String> names(JSONObject vector) {
        Map<String, String> map = new HashMap<>();
        JSONObject names = vector.optJSONObject("names");

        if (names != null) {
            JSONArray keys = names.names();

            for (int i = 0; keys != null && i < keys.length(); i++) {
                map.put(keys.optString(i), names.optString(keys.optString(i)));
            }
        }

        return map;
    }

    @Test
    public void theSharedCueVectorsGiveTheSharedSentenceCase() throws Exception {
        JSONArray all = vectors().getJSONArray("vectors");
        assertTrue(all.length() >= 40);

        for (int i = 0; i < all.length(); i++) {
            JSONObject vector = all.getJSONObject(i);
            String name = vector.getString("name");
            List<String> out = UtubotSubtitleCase.normalizeAll(Collections.singletonList(vector.getString("in")), vector.getString("lang"),
                    names(vector));

            assertEquals(name, vector.getString("out"), out.get(0));
        }
    }

    @Test
    public void theSharedTrackVectorsAreTheWholeTrackRule() throws Exception {
        JSONArray all = vectors().getJSONArray("tracks");

        for (int i = 0; i < all.length(); i++) {
            JSONObject track = all.getJSONObject(i);
            List<String> texts = new ArrayList<>();
            JSONArray in = track.getJSONArray("in");

            for (int j = 0; j < in.length(); j++) {
                texts.add(in.getString(j));
            }

            JSONArray expected = track.getJSONArray("out");
            List<String> out = UtubotSubtitleCase.normalizeAll(texts, track.getString("lang"), Collections.<String, String>emptyMap());

            for (int j = 0; j < expected.length(); j++) {
                assertEquals(track.getString("name"), expected.getString(j), out.get(j));
            }
        }
    }

    @Test
    public void theSharedDetectionThresholdsAreTheSameOnBothSides() throws Exception {
        JSONArray all = vectors().getJSONArray("detection");

        for (int i = 0; i < all.length(); i++) {
            JSONObject one = all.getJSONObject(i);
            assertEquals(one.getString("name"), one.getBoolean("caps"), UtubotSubtitleCase.isAllCaps(one.getString("text")));
        }
    }

    @Test
    public void aMixedCaseTrackIsNeverChanged() {
        List<String> texts = Arrays.asList("Hello there.", "How are you?", "I AM FINE");

        assertEquals(texts, UtubotSubtitleCase.normalizeAll(texts, "en", Collections.<String, String>emptyMap()));
    }

    @Test
    public void aTrackWithOnlyShortCuesIsNotConverted() {
        List<String> texts = Arrays.asList("OK.", "HELLO THERE, FRIEND.");

        List<String> out = UtubotSubtitleCase.normalizeAll(Arrays.asList("OK.", "NO."), "en", Collections.<String, String>emptyMap());

        assertEquals(Arrays.asList("OK.", "NO."), out);
        assertEquals("Hello there, friend.", UtubotSubtitleCase.normalizeAll(texts, "en", Collections.<String, String>emptyMap()).get(1));
    }

    @Test
    public void aTieHasNoTrackVerdictSoEachCueIsJudgedAlone() {
        List<String> texts = Arrays.asList("HELLO THERE, FRIEND.", "How are you doing today?");

        List<String> out = UtubotSubtitleCase.normalizeAll(texts, "en", Collections.<String, String>emptyMap());

        assertEquals("Hello there, friend.", out.get(0));
        assertEquals("How are you doing today?", out.get(1));
    }

    @Test
    public void caseDetectionNeedsSixLettersAndEightyPercentCaps() {
        assertFalse(UtubotSubtitleCase.isAllCaps("HELLO"));
        assertTrue(UtubotSubtitleCase.isAllCaps("HELLOW"));
        assertTrue(UtubotSubtitleCase.isAllCaps("ABCDEFGHIJkl"));
        assertFalse(UtubotSubtitleCase.isAllCaps("ABCDEFGHIjklm"));
        assertFalse(UtubotSubtitleCase.isAllCaps("Hello There"));
        assertFalse(UtubotSubtitleCase.isAllCaps(null));
    }

    @Test
    public void theTrackLanguageSetsTheCaseRules() {
        assertEquals("tr", UtubotSubtitleCase.locale("tur").getLanguage());
        assertEquals("nl", UtubotSubtitleCase.locale("nld").getLanguage());
        assertEquals("", UtubotSubtitleCase.locale("en").getLanguage());
    }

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
    public void aVttFileKeepsItsTimingsAndHeader() {
        String vtt = "WEBVTT\n\n00:00:01.000 --> 00:00:03.000\nHELLO THERE, FRIEND.\n\n00:00:04.000 --> 00:00:06.000\n[MUSIC PLAYING]\n";

        String out = UtubotSubtitleCase.normalizeVtt(vtt, "en");

        assertEquals("WEBVTT\n\n00:00:01.000 --> 00:00:03.000\nHello there, friend.\n\n00:00:04.000 --> 00:00:06.000\n[MUSIC PLAYING]\n", out);
    }

    @Test
    public void aVttWithAnEmptyCueKeepsTheNextCueText() {
        String vtt = "WEBVTT\n\n00:00:01.000 --> 00:00:03.000\n\n00:00:04.000 --> 00:00:06.000\nHELLO THERE, FRIEND.\n";

        String out = UtubotSubtitleCase.normalizeVtt(vtt, "en");

        assertEquals("WEBVTT\n\n00:00:01.000 --> 00:00:03.000\n\n00:00:04.000 --> 00:00:06.000\nHello there, friend.\n", out);
    }

    @Test
    public void aVttOfMixedCaseIsReturnedUnchanged() {
        String vtt = "WEBVTT\n\n00:00:01.000 --> 00:00:03.000\nHello there.\n";

        assertEquals(vtt, UtubotSubtitleCase.normalizeVtt(vtt, "en"));
    }

    @Test
    public void aLearnedNameComesFromTheMixedCaseCues() {
        Map<String, String> learned = UtubotSubtitleCase.learnNames(Arrays.asList("We met Sarah today.", "SARAH IS LATE NOW."));

        assertEquals("Sarah", learned.get("sarah"));
        assertEquals("Sarah is late now.", UtubotSubtitleCase.normalizeAll(Arrays.asList("SARAH IS LATE NOW.", "WE ARE HERE NOW."), "en",
                learned).get(0));
    }
}
