package com.liskovsoft.smartyoutubetv2.common.utubot;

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
    public void theDetectionThresholdsMatchTheVectors() throws Exception {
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
    public void aNullOrEmptyTextIsReturnedAsItIs() {
        UtubotSubtitleCase.Track track = new UtubotSubtitleCase.Track("en", Collections.<String, String>emptyMap());

        assertEquals("", track.apply(null));
        assertEquals("", track.apply(""));
        assertEquals(Arrays.asList(null, ""),
                UtubotSubtitleCase.normalizeAll(Arrays.asList(null, ""), "en", Collections.<String, String>emptyMap()));
    }

    @Test
    public void aLearnedNameComesFromTheMixedCaseCues() {
        Map<String, String> learned = UtubotSubtitleCase.learnNames(Arrays.asList("We met Sarah today.", "SARAH IS LATE NOW."));

        assertEquals("Sarah", learned.get("sarah"));
        assertEquals("Sarah is late now.", UtubotSubtitleCase.normalizeAll(Arrays.asList("SARAH IS LATE NOW.", "WE ARE HERE NOW."), "en",
                learned).get(0));
    }
}
