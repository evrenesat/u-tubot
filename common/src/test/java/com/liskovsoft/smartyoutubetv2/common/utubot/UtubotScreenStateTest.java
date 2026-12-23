package com.liskovsoft.smartyoutubetv2.common.utubot;

import org.json.JSONArray;
import org.json.JSONObject;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotScreenStateTest {
    private static UtubotScreenState.Card card(int i) {
        return new UtubotScreenState.Card("vid" + String.format("%08d", i), "Title " + i, "https://img.example/" + i + ".jpg");
    }

    @Test
    public void aBrowseScreenNamesItsFocusedCardAndVisibleCards() throws Exception {
        List<UtubotScreenState.Card> visible = new ArrayList<>();
        visible.add(card(1));
        visible.add(card(2));

        JSONObject doc = UtubotScreenState.build(UtubotScreenState.BROWSE, null, card(1), visible, null, 12.5);

        assertEquals("browse", doc.getString("screen"));
        assertFalse(doc.has("query"));
        assertFalse(doc.has("video_id"));
        assertEquals(12.5, doc.getDouble("at"), 0.0);
        JSONObject focused = doc.getJSONObject("focused");
        assertEquals("vid00000001", focused.getString("video_id"));
        assertEquals("Title 1", focused.getString("title"));
        assertEquals("https://img.example/1.jpg", focused.getString("thumbnail"));
        JSONArray cards = doc.getJSONArray("visible");
        assertEquals(2, cards.length());
        assertFalse(cards.getJSONObject(0).has("thumbnail"));
    }

    @Test
    public void aSearchScreenCarriesItsQuery() throws Exception {
        JSONObject doc = UtubotScreenState.build(UtubotScreenState.SEARCH, "lo-fi beats", null, new ArrayList<>(), null, 1);

        assertEquals("search", doc.getString("screen"));
        assertEquals("lo-fi beats", doc.getString("query"));
        assertFalse(doc.has("focused"));
        assertEquals(0, doc.getJSONArray("visible").length());
    }

    @Test
    public void aChannelScreenHasNoQueryAndNoPlayback() throws Exception {
        JSONObject doc = UtubotScreenState.build(UtubotScreenState.CHANNEL, null, null, new ArrayList<>(), null, 1);

        assertEquals("channel", doc.getString("screen"));
        assertFalse(doc.has("query"));
        assertFalse(doc.has("video_id"));
        assertFalse(doc.has("paused"));
    }

    @Test
    public void thePlayerCarriesTheVideoPositionDurationAndPausedState() throws Exception {
        UtubotScreenState.Playback playback = new UtubotScreenState.Playback("abcdefghijk", "A video", 61.25, 300, true, null);

        JSONObject doc = UtubotScreenState.build(UtubotScreenState.PLAYER, null, null, new ArrayList<>(), playback, 1);

        assertEquals("player", doc.getString("screen"));
        assertEquals("abcdefghijk", doc.getString("video_id"));
        assertEquals("A video", doc.getString("title"));
        assertEquals(61.25, doc.getDouble("position_s"), 0.0);
        assertEquals(300.0, doc.getDouble("duration_s"), 0.0);
        assertTrue(doc.getBoolean("paused"));
        assertFalse(doc.has("film"));
    }

    @Test
    public void aFilmCarriesItsIdNameAndStreamAddress() throws Exception {
        UtubotFilmPlay film = new UtubotFilmPlay("tt0111161", "movie", "tt0111161", "The Film", null, 0, 0,
                "https://stream.example/a.mkv", "a.mkv", 0, 0);
        UtubotScreenState.Playback playback = new UtubotScreenState.Playback(null, null, 5, 7200, false, film);

        JSONObject doc = UtubotScreenState.build(UtubotScreenState.FILM, null, null, new ArrayList<>(), playback, 1);

        JSONObject out = doc.getJSONObject("film");
        assertEquals(film.videoId(), out.getString("id"));
        assertFalse(out.getString("name").isEmpty());
        assertEquals("https://stream.example/a.mkv", out.getString("stream_url"));
        assertFalse(doc.has("video_id"));
        assertFalse(doc.getBoolean("paused"));
    }

    @Test
    public void visibleCardsAreCappedAtThirtyAndCardsWithoutAVideoIdAreDropped() throws Exception {
        List<UtubotScreenState.Card> visible = new ArrayList<>();
        visible.add(new UtubotScreenState.Card("", "no id", null));

        for (int i = 0; i < 40; i++) {
            visible.add(card(i));
        }

        JSONObject doc = UtubotScreenState.build(UtubotScreenState.BROWSE, null, null, visible, null, 1);

        assertEquals(UtubotScreenState.VISIBLE_MAX, doc.getJSONArray("visible").length());
        assertEquals("vid00000000", doc.getJSONArray("visible").getJSONObject(0).getString("video_id"));
    }

    @Test
    public void emptyTextIsLeftOut() throws Exception {
        JSONObject doc = UtubotScreenState.build(UtubotScreenState.SEARCH, "", new UtubotScreenState.Card("abcdefghijk", "", null),
                new ArrayList<>(), null, 1);

        assertFalse(doc.has("query"));
        assertFalse(doc.getJSONObject("focused").has("title"));
    }

    @Test
    public void aQueryLongerThanTheBackendLimitIsClipped() throws Exception {
        StringBuilder query = new StringBuilder();

        for (int i = 0; i < 301; i++) {
            query.append('a');
        }

        JSONObject doc = UtubotScreenState.build(UtubotScreenState.SEARCH, query.toString(), null, new ArrayList<>(), null, 1);

        assertEquals(300, doc.getString("query").length());
    }

    @Test
    public void aVisibleCardWithoutAYouTubeIdIsDropped() throws Exception {
        List<UtubotScreenState.Card> visible = new ArrayList<>();
        visible.add(new UtubotScreenState.Card("tt0111161", "a film", null));
        visible.add(card(0));

        JSONObject doc = UtubotScreenState.build(UtubotScreenState.BROWSE, null, null, visible, null, 1);

        JSONArray cards = doc.getJSONArray("visible");
        assertEquals(1, cards.length());
        assertEquals("vid00000000", cards.getJSONObject(0).getString("video_id"));
    }

    @Test
    public void aFocusedCardWithoutAYouTubeIdIsDropped() throws Exception {
        JSONObject doc = UtubotScreenState.build(UtubotScreenState.BROWSE, null, new UtubotScreenState.Card("tt0111161", "a film", null),
                new ArrayList<>(), null, 1);

        assertFalse(doc.has("focused"));
    }

    @Test
    public void theShareOffDocumentIsOnlyTheOtherScreen() throws Exception {
        JSONObject off = UtubotScreenState.off();

        assertEquals(1, off.length());
        assertEquals("other", off.getString("screen"));
        assertNull(off.opt("focused"));
    }

    @Test
    public void thePlaybackCarriesItsSpeedAndTheTimingFieldsAreOptional() throws Exception {
        UtubotScreenState.Playback playback = new UtubotScreenState.Playback("abcdefghijk", "T", 5, 100, false, null, 1.5);

        JSONObject plain = UtubotScreenState.build(UtubotScreenState.PLAYER, null, null, new ArrayList<>(), playback, 1);
        assertEquals(1.5, plain.getDouble("speed"), 0.0001);
        assertFalse(plain.has("changed_ago_ms"));
        assertFalse(plain.has("sampled_ago_ms"));

        JSONObject timed = UtubotScreenState.build(UtubotScreenState.PLAYER, null, null, new ArrayList<>(), playback, 1, 2500, 40);
        assertEquals(2500, timed.getLong("changed_ago_ms"));
        assertEquals(40, timed.getLong("sampled_ago_ms"));
    }

    @Test
    public void aSpeedThatIsNotPositiveFallsBackToNormal() {
        assertEquals(1.0, new UtubotScreenState.Playback("abcdefghijk", "T", 5, 100, false, null, 0).speed, 0.0);
    }

    @Test
    public void awayIsAScreenKindWithNoPlayback() throws Exception {
        JSONObject doc = UtubotScreenState.build(UtubotScreenState.AWAY, null, null, new ArrayList<>(), null, 1, 0, 0);

        assertEquals("away", doc.getString("screen"));
        assertFalse(doc.has("sampled_ago_ms"));
        assertFalse(doc.has("position_s"));
    }

    @Test
    public void aFilmWithAllFactsCarriesThem() throws Exception {
        UtubotFilmPlay film = new UtubotFilmPlay("tt0111161", "movie", "tt0111161", "The Film", null, 0, 0,
                "https://host/secret-key/a.mkv", "a.mkv", 0, 1234);
        film.setReleaseDurationMs(7_200_000);
        film.setStreamFps(23.976f);
        film.setSubtitleLanguage("tr");
        UtubotScreenState.Playback playback = new UtubotScreenState.Playback(null, null, 5, 7200, false, film);

        JSONObject out = UtubotScreenState.build(UtubotScreenState.FILM, null, null, new ArrayList<>(), playback, 1).getJSONObject("film");

        assertEquals("film", out.getString("source_kind"));
        assertEquals("imdb:tt0111161", out.getString("source_key"));
        assertEquals("a.mkv|1234", out.getString("release_key"));
        assertEquals(7_200_000L, out.getLong("release_duration_ms"));
        assertEquals("a.mkv", out.getString("file_name"));
        assertEquals(1234L, out.getLong("stream_size"));
        assertEquals(23.976, out.getDouble("stream_fps"), 0.0001);
        assertEquals("tr", out.getString("sub_lang"));
        assertEquals("https://host/secret-key/a.mkv", out.getString("stream_url"));
        assertFalse(out.has("poster"));
    }

    @Test
    public void unknownFilmFactsAreOmittedNotSentEmpty() throws Exception {
        UtubotFilmPlay film = new UtubotFilmPlay("tt0111161", "movie", "tt0111161", "The Film", null, 0, 0,
                "https://stream.example/a.mkv", "", 0, 0);
        UtubotScreenState.Playback playback = new UtubotScreenState.Playback(null, null, 5, 7200, false, film);

        JSONObject out = UtubotScreenState.build(UtubotScreenState.FILM, null, null, new ArrayList<>(), playback, 1).getJSONObject("film");

        assertEquals("film", out.getString("source_kind"));
        assertEquals("imdb:tt0111161", out.getString("source_key"));
        assertFalse(out.has("file_name"));
        assertFalse(out.has("stream_size"));
        assertFalse(out.has("stream_fps"));
        assertFalse(out.has("sub_lang"));
        assertFalse(out.has("release_duration_ms"));
        assertFalse(out.has("release_key"));
    }

    @Test
    public void theFilmFactsAreTheOnesTheCutQueryCarries() throws Exception {
        UtubotFilmPlay film = new UtubotFilmPlay("tt0944947", "series", "tt0944947", "Show", null, 2, 5,
                "https://host/k/ep.mkv", "ep.mkv", 0, 777);
        film.setReleaseDurationMs(2_700_000);
        film.setStreamFps(25f);
        film.setSubtitleLanguage("de");
        UtubotScreenState.Playback playback = new UtubotScreenState.Playback(null, null, 5, 2700, false, film);
        JSONObject out = UtubotScreenState.build(UtubotScreenState.FILM, null, null, new ArrayList<>(), playback, 1).getJSONObject("film");

        okhttp3.HttpUrl.Builder url = new okhttp3.HttpUrl.Builder().scheme("https").host("u.example").addPathSegment("x");
        UtubotClient.addFilmFacts(url, UtubotModels.FilmMeta.of(film));
        okhttp3.HttpUrl built = url.build();

        java.util.Iterator<String> keys = out.keys();
        int count = 0;
        while (keys.hasNext()) {
            String key = keys.next();
            if (key.equals("stream_url") || key.equals("id") || key.equals("name")) {
                continue;
            }
            count++;
            assertEquals(key, String.valueOf(out.get(key)), built.queryParameter(key));
        }
        assertEquals(8, count);
        assertEquals("imdb:tt0944947:S2E5", built.queryParameter("source_key"));
    }

    @Test
    public void aNonFilmPlayerHasNoFilmObject() throws Exception {
        UtubotScreenState.Playback playback = new UtubotScreenState.Playback("abcdefghijk", "A video", 1, 300, false, null);

        JSONObject doc = UtubotScreenState.build(UtubotScreenState.PLAYER, null, null, new ArrayList<>(), playback, 1);

        assertFalse(doc.has("film"));
        assertEquals("abcdefghijk", doc.getString("video_id"));
        assertEquals("A video", doc.getString("title"));
    }

    private static UtubotFilmPlay film() {
        return new UtubotFilmPlay("tt0234456", "movie", "tt0234456", "Big Buck Bunny", null, 0, 0, "http://127.0.0.1/Big.mkv", "Big.mkv", 0, 1000000L);
    }

    private static UtubotScreenState.Line line(double startS, String text) {
        return new UtubotScreenState.Line(startS, text);
    }

    private static JSONObject filmDoc(UtubotScreenState.Playback playback) throws Exception {
        return UtubotScreenState.build(UtubotScreenState.FILM, null, null, new ArrayList<>(), playback, 1);
    }

    @Test
    public void aFilmStateCarriesTheLinesInTheWindowAroundThePosition() throws Exception {
        List<UtubotScreenState.Line> lines = new ArrayList<>();
        lines.add(line(74.9, "too early"));
        lines.add(line(75.0, "first"));
        lines.add(line(90.0, "middle"));
        lines.add(line(100.0, "last"));
        lines.add(line(100.1, "too late"));

        JSONObject doc = filmDoc(new UtubotScreenState.Playback(null, null, 95, 600, true, film()).withSubtitles(lines));

        JSONArray near = doc.getJSONObject("film").getJSONArray("subtitles_near");
        assertEquals(3, near.length());
        assertEquals(75.0, near.getJSONObject(0).getDouble("t_s"), 0.0);
        assertEquals("first", near.getJSONObject(0).getString("text"));
        assertEquals("last", near.getJSONObject(2).getString("text"));
    }

    @Test
    public void theLinesAreSentInTimeOrderWhateverTheOrderTheyWereRead() throws Exception {
        List<UtubotScreenState.Line> lines = new ArrayList<>();
        lines.add(line(12, "b"));
        lines.add(line(10, "a"));

        JSONObject doc = filmDoc(new UtubotScreenState.Playback(null, null, 12, 600, false, film()).withSubtitles(lines));

        JSONArray near = doc.getJSONObject("film").getJSONArray("subtitles_near");
        assertEquals("a", near.getJSONObject(0).getString("text"));
        assertEquals("b", near.getJSONObject(1).getString("text"));
    }

    @Test
    public void theLinesAreCappedAtThirtyAndTheirTextAtTwoHundredCharacters() throws Exception {
        List<UtubotScreenState.Line> lines = new ArrayList<>();
        for (int i = 0; i < 40; i++) {
            lines.add(line(100 + i * 0.1, "line " + i));
        }
        String longText = "x";
        for (int i = 0; i < 300; i++) {
            longText += "y";
        }
        lines.add(line(99, longText));

        JSONObject doc = filmDoc(new UtubotScreenState.Playback(null, null, 100, 600, false, film()).withSubtitles(lines));

        JSONArray near = doc.getJSONObject("film").getJSONArray("subtitles_near");
        assertEquals(UtubotScreenState.NEAR_MAX, near.length());
        assertEquals(99.0, near.getJSONObject(0).getDouble("t_s"), 0.0);
        assertEquals(UtubotScreenState.NEAR_TEXT_MAX, near.getJSONObject(0).getString("text").length());
    }

    @Test
    public void markupIsStrippedAndWhiteSpaceCollapsed() throws Exception {
        List<UtubotScreenState.Line> lines = new ArrayList<>();
        lines.add(line(10, "<i>Hello</i>   {\\an8}there\n  friend"));
        lines.add(line(11, "<font color=\"#fff\">  </font>"));

        JSONObject doc = filmDoc(new UtubotScreenState.Playback(null, null, 10, 600, false, film()).withSubtitles(lines));

        JSONArray near = doc.getJSONObject("film").getJSONArray("subtitles_near");
        assertEquals(1, near.length());
        assertEquals("Hello there friend", near.getJSONObject(0).getString("text"));
    }

    @Test
    public void noLinesInTheWindowOrNoLinesAtAllOmitsTheField() throws Exception {
        List<UtubotScreenState.Line> far = Collections.singletonList(line(500, "far away"));

        assertFalse(filmDoc(new UtubotScreenState.Playback(null, null, 10, 600, false, film())).getJSONObject("film").has("subtitles_near"));
        assertFalse(filmDoc(new UtubotScreenState.Playback(null, null, 10, 600, false, film()).withSubtitles(far))
                .getJSONObject("film").has("subtitles_near"));
    }

    @Test
    public void aNonFilmPlaybackNeverCarriesSubtitles() throws Exception {
        UtubotScreenState.Playback playback = new UtubotScreenState.Playback("abcdefghijk", "A video", 10, 300, false, null)
                .withSubtitles(Collections.singletonList(line(10, "hi")));

        JSONObject doc = UtubotScreenState.build(UtubotScreenState.PLAYER, null, null, new ArrayList<>(), playback, 1);

        assertFalse(doc.has("film"));
    }
}
