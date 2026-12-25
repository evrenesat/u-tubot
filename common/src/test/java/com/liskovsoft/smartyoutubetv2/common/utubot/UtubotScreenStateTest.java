package com.liskovsoft.smartyoutubetv2.common.utubot;

import org.json.JSONArray;
import org.json.JSONException;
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

    @Test
    public void aVideoWithANextCarriesTheNextObject() throws Exception {
        UtubotScreenState.Playback playback = new UtubotScreenState.Playback("abcdefghijk", "A video", 1, 300, false, null)
                .withNext(new UtubotScreenState.Card("zycdefghijk", "Next clip", null));

        JSONObject doc = UtubotScreenState.build(UtubotScreenState.PLAYER, null, null, new ArrayList<>(), playback, 1);

        JSONObject next = doc.getJSONObject("next");
        assertEquals("zycdefghijk", next.getString("video_id"));
        assertEquals("Next clip", next.getString("title"));
    }

    @Test
    public void aFilmNeverCarriesANext() throws Exception {
        UtubotFilmPlay film = new UtubotFilmPlay("tt0111161", "movie", "tt0111161", "The Film", null, 0, 0,
                "https://stream.example/a.mkv", "a.mkv", 0, 0);
        UtubotScreenState.Playback playback = new UtubotScreenState.Playback(null, null, 5, 7200, false, film)
                .withNext(new UtubotScreenState.Card("zycdefghijk", "Next clip", null));

        JSONObject doc = UtubotScreenState.build(UtubotScreenState.FILM, null, null, new ArrayList<>(), playback, 1);

        assertFalse(doc.has("next"));
    }

    @Test
    public void aNextWithoutAYouTubeIdIsLeftOut() throws Exception {
        UtubotScreenState.Playback badId = new UtubotScreenState.Playback("abcdefghijk", "A video", 1, 300, false, null)
                .withNext(new UtubotScreenState.Card("tt0111161", "A film", null));
        UtubotScreenState.Playback without = new UtubotScreenState.Playback("abcdefghijk", "A video", 1, 300, false, null);

        JSONObject badIdDoc = UtubotScreenState.build(UtubotScreenState.PLAYER, null, null, new ArrayList<>(), badId, 1);
        JSONObject withoutDoc = UtubotScreenState.build(UtubotScreenState.PLAYER, null, null, new ArrayList<>(), without, 1);

        assertFalse(badIdDoc.has("next"));
        assertFalse(withoutDoc.has("next"));
    }

    @Test
    public void atAndWithSubtitlesKeepTheNext() {
        UtubotScreenState.Playback playback = new UtubotScreenState.Playback("abcdefghijk", "A video", 1, 300, false, null)
                .withNext(new UtubotScreenState.Card("zycdefghijk", "Next clip", null));

        assertEquals("zycdefghijk", playback.at(2, 300, true).next.videoId);
        assertEquals("zycdefghijk", playback.at(2, 300, true, 1.5).next.videoId);
        assertEquals("zycdefghijk", playback.withSubtitles(Collections.<UtubotScreenState.Line>emptyList()).next.videoId);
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

    private static UtubotScreenState.Card movie(String imdb, String name) {
        return new UtubotScreenState.Card(UtubotScreenState.KIND_MOVIE, imdb, name, "https://img.example/" + imdb + ".jpg", "Film", -1);
    }

    private static UtubotScreenState.Card series(String imdb, String name) {
        return new UtubotScreenState.Card(UtubotScreenState.KIND_SERIES, imdb, name, null, "Series", 40);
    }

    /** Eleven characters, the youtube id form: the prefix is one letter and the index is eight digits */
    private static List<UtubotScreenState.Card> youTube(String prefix, int count) {
        List<UtubotScreenState.Card> cards = new ArrayList<>();

        for (int i = 0; i < count; i++) {
            cards.add(new UtubotScreenState.Card(UtubotScreenState.KIND_VIDEO, prefix.charAt(0) + String.format("%010d", i), "Clip " + i,
                    null, "Channel", -1));
        }

        return cards;
    }

    private static UtubotScreenState.Extras extras(List<UtubotScreenState.Row> rows) {
        return new UtubotScreenState.Extras(new UtubotScreenState.Section(28, "Films"), rows, "Films", null);
    }

    @Test
    public void visibleKeepsOnlyVideoCardsSoAServerWithoutFilmCardsStillAccepts() throws Exception {
        List<UtubotScreenState.Card> cards = new ArrayList<>();
        cards.add(movie("tt0111161", "The Shawshank Redemption"));
        cards.add(series("tt0944947", "Game of Thrones"));
        cards.add(card(1));

        JSONObject doc = UtubotScreenState.build(UtubotScreenState.BROWSE, null, null, cards, null, 1, -1, -1, UtubotScreenState.Extras.NONE);

        JSONArray visible = doc.getJSONArray("visible");
        assertEquals(1, visible.length());
        JSONObject video = visible.getJSONObject(0);
        assertEquals("video", video.getString("kind"));
        assertEquals("vid00000001", video.getString("video_id"));
        assertEquals("vid00000001", video.getString("id"));
    }

    @Test
    public void aFilmCardInRowsIsSentWithItsKindIdSubtitleAndProgress() throws Exception {
        List<UtubotScreenState.Card> row = new ArrayList<>();
        row.add(movie("tt0111161", "The Shawshank Redemption"));
        row.add(series("tt0944947", "Game of Thrones"));
        List<UtubotScreenState.Row> rows = new ArrayList<>();
        rows.add(new UtubotScreenState.Row("Films", row, true));

        JSONArray out = UtubotScreenState.build(UtubotScreenState.BROWSE, null, null, new ArrayList<>(), null, 1, -1, -1, extras(rows))
                .getJSONArray("rows").getJSONObject(0).getJSONArray("cards");

        assertEquals(2, out.length());
        JSONObject first = out.getJSONObject(0);
        assertEquals("movie", first.getString("kind"));
        assertEquals("tt0111161", first.getString("id"));
        assertEquals("The Shawshank Redemption", first.getString("title"));
        assertEquals("Film", first.getString("subtitle"));
        assertFalse(first.has("video_id"));
        assertFalse(first.has("progress"));
        JSONObject second = out.getJSONObject(1);
        assertEquals("series", second.getString("kind"));
        assertEquals(40, second.getInt("progress"));
    }

    @Test
    public void aFocusedFilmCardIsSentInRowsAndFlaggedFocusedThere() throws Exception {
        UtubotScreenState.Card focused = movie("tt0111161", "The Shawshank Redemption");
        List<UtubotScreenState.Card> row = new ArrayList<>();
        row.add(focused);
        List<UtubotScreenState.Row> rows = new ArrayList<>();
        rows.add(new UtubotScreenState.Row("Films", row, true));

        JSONObject doc = UtubotScreenState.build(UtubotScreenState.BROWSE, null, focused, new ArrayList<>(), null, 1, -1, -1, extras(rows));

        assertEquals("tt0111161", doc.getJSONObject("focused").getString("id"));
        JSONObject out = doc.getJSONArray("rows").getJSONObject(0).getJSONArray("cards").getJSONObject(0);
        assertEquals("tt0111161", out.getString("id"));
        assertTrue(out.getBoolean("focused"));
    }

    @Test
    public void aCardCarriesItsYearWhenKnownAndAnEmptyYearIsLeftOut() throws Exception {
        List<UtubotScreenState.Card> cards = new ArrayList<>();
        cards.add(new UtubotScreenState.Card(UtubotScreenState.KIND_MOVIE, "tt0111161", "Shawshank", null, "Film", -1, "1994", -1));
        cards.add(new UtubotScreenState.Card(UtubotScreenState.KIND_MOVIE, "tt0068646", "Godfather", null, "Film", -1, "1972-1975", -1));
        cards.add(new UtubotScreenState.Card(UtubotScreenState.KIND_MOVIE, "tt0000001", "Unknown", null, "Film", -1, "", -1));
        List<UtubotScreenState.Row> rows = new ArrayList<>();
        rows.add(new UtubotScreenState.Row("Films", cards, false));

        JSONArray out = UtubotScreenState.build(UtubotScreenState.BROWSE, null, null, new ArrayList<>(), null, 1, -1, -1, extras(rows))
                .getJSONArray("rows").getJSONObject(0).getJSONArray("cards");

        assertEquals(1994, out.getJSONObject(0).getInt("year"));
        assertEquals(1972, out.getJSONObject(1).getInt("year"));
        assertFalse(out.getJSONObject(2).has("year"));
    }

    @Test
    public void aCardRatingIsSentWhenKnownAndInTheBackendRangeOnly() throws Exception {
        List<UtubotScreenState.Card> cards = new ArrayList<>();
        cards.add(new UtubotScreenState.Card(UtubotScreenState.KIND_MOVIE, "tt0111161", "Shawshank", null, "Film", -1, "1994", 9.3));
        cards.add(new UtubotScreenState.Card(UtubotScreenState.KIND_MOVIE, "tt0000001", "Unrated", null, "Film", -1, "", -1));
        cards.add(new UtubotScreenState.Card(UtubotScreenState.KIND_MOVIE, "tt0000002", "Odd", null, "Film", -1, "", 150));
        List<UtubotScreenState.Row> rows = new ArrayList<>();
        rows.add(new UtubotScreenState.Row("Films", cards, false));

        JSONArray out = UtubotScreenState.build(UtubotScreenState.BROWSE, null, null, new ArrayList<>(), null, 1, -1, -1, extras(rows))
                .getJSONArray("rows").getJSONObject(0).getJSONArray("cards");

        assertEquals(9.3, out.getJSONObject(0).getDouble("rating"), 0.0);
        assertFalse(out.getJSONObject(1).has("rating"));
        assertFalse(out.getJSONObject(2).has("rating"));
    }

    @Test
    public void aYearOutsideTheBackendRangeIsLeftOutAndTheBoundsAreKept() throws Exception {
        List<UtubotScreenState.Card> cards = new ArrayList<>();
        cards.add(new UtubotScreenState.Card(UtubotScreenState.KIND_MOVIE, "tt1", "Old", null, "Film", -1, "1700", -1));
        cards.add(new UtubotScreenState.Card(UtubotScreenState.KIND_MOVIE, "tt2", "New", null, "Film", -1, "9999", -1));
        cards.add(new UtubotScreenState.Card(UtubotScreenState.KIND_MOVIE, "tt3", "Floor", null, "Film", -1, "1800", -1));
        cards.add(new UtubotScreenState.Card(UtubotScreenState.KIND_MOVIE, "tt4", "Ceiling", null, "Film", -1, "2200", -1));
        List<UtubotScreenState.Row> rows = new ArrayList<>();
        rows.add(new UtubotScreenState.Row("Films", cards, false));

        JSONArray out = UtubotScreenState.build(UtubotScreenState.BROWSE, null, null, new ArrayList<>(), null, 1, -1, -1, extras(rows))
                .getJSONArray("rows").getJSONObject(0).getJSONArray("cards");

        assertFalse(out.getJSONObject(0).has("year"));
        assertFalse(out.getJSONObject(1).has("year"));
        assertEquals(1800, out.getJSONObject(2).getInt("year"));
        assertEquals(2200, out.getJSONObject(3).getInt("year"));
    }

    @Test
    public void aRatingAtTheBoundsIsSentAndOutsideTheRangeIsNot() throws Exception {
        List<UtubotScreenState.Card> cards = new ArrayList<>();
        cards.add(new UtubotScreenState.Card(UtubotScreenState.KIND_MOVIE, "tt1", "Zero", null, "Film", -1, "", 0));
        cards.add(new UtubotScreenState.Card(UtubotScreenState.KIND_MOVIE, "tt2", "Top", null, "Film", -1, "", 100));
        cards.add(new UtubotScreenState.Card(UtubotScreenState.KIND_MOVIE, "tt3", "Over", null, "Film", -1, "", 100.5));
        List<UtubotScreenState.Row> rows = new ArrayList<>();
        rows.add(new UtubotScreenState.Row("Films", cards, false));

        JSONArray out = UtubotScreenState.build(UtubotScreenState.BROWSE, null, null, new ArrayList<>(), null, 1, -1, -1, extras(rows))
                .getJSONArray("rows").getJSONObject(0).getJSONArray("cards");

        assertEquals(0, out.getJSONObject(0).getDouble("rating"), 0.0);
        assertEquals(100, out.getJSONObject(1).getDouble("rating"), 0.0);
        assertFalse(out.getJSONObject(2).has("rating"));
    }

    @Test
    public void aFocusedChannelOrPlaylistIsNotSentAsTheFocusedCard() throws Exception {
        UtubotScreenState.Card channel = new UtubotScreenState.Card(UtubotScreenState.KIND_CHANNEL, "UCabcdefghijklmnopqrstuv", "A channel", null, null, -1);

        JSONObject doc = UtubotScreenState.build(UtubotScreenState.BROWSE, null, channel, new ArrayList<>(), null, 1);

        assertFalse(doc.has("focused"));
    }

    @Test
    public void aFocusedRowWithNoValidCardGivesNoRowTitleAndNoRowSlot() throws Exception {
        List<UtubotScreenState.Card> cards = new ArrayList<>();
        cards.add(new UtubotScreenState.Card(UtubotScreenState.KIND_MOVIE, "", "no id", null, null, -1));
        List<UtubotScreenState.Row> rows = new ArrayList<>();
        rows.add(new UtubotScreenState.Row("Empty focus", cards, true));
        rows.add(new UtubotScreenState.Row("Films", Collections.singletonList(card(1)), false));

        JSONObject doc = UtubotScreenState.build(UtubotScreenState.BROWSE, null, null, new ArrayList<>(), null, 1, -1, -1, extras(rows));

        assertFalse(doc.has("row"));
        assertEquals(1, doc.getJSONArray("rows").length());
    }

    @Test
    public void aRowWithNoValidCardIsLeftOut() throws Exception {
        List<UtubotScreenState.Card> cards = new ArrayList<>();
        cards.add(new UtubotScreenState.Card(UtubotScreenState.KIND_MOVIE, "", "no id", null, null, -1));
        List<UtubotScreenState.Row> rows = new ArrayList<>();
        rows.add(new UtubotScreenState.Row("Empty", cards, false));
        rows.add(new UtubotScreenState.Row("Films", Collections.singletonList(card(1)), false));

        JSONArray out = UtubotScreenState.build(UtubotScreenState.BROWSE, null, null, new ArrayList<>(), null, 1, -1, -1, extras(rows))
                .getJSONArray("rows");

        assertEquals(1, out.length());
        assertEquals("Films", out.getJSONObject(0).getString("title"));
    }

    @Test
    public void aChannelOrPlaylistCardIsSentInRowsNotInVisible() throws Exception {
        List<UtubotScreenState.Card> cards = new ArrayList<>();
        cards.add(new UtubotScreenState.Card(UtubotScreenState.KIND_CHANNEL, "UCabcdefghijklmnopqrstuv", "A channel", null, null, -1));
        cards.add(new UtubotScreenState.Card(UtubotScreenState.KIND_PLAYLIST, "PLxyz", "A list", null, "Me", -1));
        List<UtubotScreenState.Row> rows = new ArrayList<>();
        rows.add(new UtubotScreenState.Row("Subscriptions", cards, false));

        JSONObject doc = UtubotScreenState.build(UtubotScreenState.BROWSE, null, null, cards, null, 1, -1, -1, extras(rows));

        assertEquals(0, doc.getJSONArray("visible").length());
        JSONArray out = doc.getJSONArray("rows").getJSONObject(0).getJSONArray("cards");
        assertEquals("channel", out.getJSONObject(0).getString("kind"));
        assertEquals("playlist", out.getJSONObject(1).getString("kind"));
    }

    @Test
    public void aFilmCardWithNoIdIsDroppedFromRows() throws Exception {
        List<UtubotScreenState.Card> cards = new ArrayList<>();
        cards.add(new UtubotScreenState.Card(UtubotScreenState.KIND_MOVIE, "", "no id", null, null, -1));
        cards.add(card(1));
        List<UtubotScreenState.Row> rows = new ArrayList<>();
        rows.add(new UtubotScreenState.Row("Films", cards, false));

        JSONArray out = UtubotScreenState.build(UtubotScreenState.BROWSE, null, null, new ArrayList<>(), null, 1, -1, -1, extras(rows))
                .getJSONArray("rows").getJSONObject(0).getJSONArray("cards");

        assertEquals(1, out.length());
        assertEquals("video", out.getJSONObject(0).getString("kind"));
    }

    @Test
    public void theFocusedFilmCardIsSentAsFocusedWithItsThumbnail() throws Exception {
        UtubotScreenState.Card focused = movie("tt0111161", "The Shawshank Redemption");

        JSONObject doc = UtubotScreenState.build(UtubotScreenState.BROWSE, null, focused, Collections.singletonList(focused), null, 1);

        JSONObject out = doc.getJSONObject("focused");
        assertEquals("movie", out.getString("kind"));
        assertEquals("tt0111161", out.getString("id"));
        assertEquals("https://img.example/tt0111161.jpg", out.getString("thumbnail"));
        assertEquals(0, doc.getJSONArray("visible").length());
    }

    @Test
    public void theFocusedVideoCardIsFlaggedOnlyInTheVisibleListItIsIn() throws Exception {
        List<UtubotScreenState.Card> cards = new ArrayList<>();
        cards.add(card(1));
        cards.add(card(2));
        cards.add(movie("tt0111161", "A"));

        JSONArray visible = UtubotScreenState.build(UtubotScreenState.BROWSE, null, cards.get(1), cards, null, 1).getJSONArray("visible");

        assertEquals(2, visible.length());
        assertFalse(visible.getJSONObject(0).has("focused"));
        assertTrue(visible.getJSONObject(1).getBoolean("focused"));
    }

    @Test
    public void theSectionRowsAndFilterAreSent() throws Exception {
        List<UtubotScreenState.Card> row = new ArrayList<>();
        row.add(movie("tt0111161", "The Shawshank Redemption"));
        row.add(series("tt0944947", "Game of Thrones"));
        List<UtubotScreenState.Row> rows = new ArrayList<>();
        rows.add(new UtubotScreenState.Row("Library: Movies", row, false));
        rows.add(new UtubotScreenState.Row("Popular - Series", Collections.singletonList(card(2)), true));

        JSONObject doc = UtubotScreenState.build(UtubotScreenState.BROWSE, null, null, new ArrayList<>(), null, 1, -1, -1, extras(rows));

        JSONObject section = doc.getJSONObject("section");
        assertEquals(28, section.getInt("id"));
        assertEquals("Films", section.getString("label"));
        assertEquals("Popular - Series", doc.getString("row"));
        assertEquals("Films", doc.getString("filter"));
        JSONArray out = doc.getJSONArray("rows");
        assertEquals(2, out.length());
        assertEquals("Library: Movies", out.getJSONObject(0).getString("title"));
        assertFalse(out.getJSONObject(0).has("focused"));
        assertEquals("movie", out.getJSONObject(0).getJSONArray("cards").getJSONObject(0).getString("kind"));
        assertEquals(2, out.getJSONObject(0).getJSONArray("cards").length());
        assertTrue(out.getJSONObject(1).getBoolean("focused"));
    }

    @Test
    public void theDetailScreenCarriesTitleYearSeasonAndEpisode() throws Exception {
        UtubotScreenState.Extras detail = new UtubotScreenState.Extras(null, new ArrayList<UtubotScreenState.Row>(), null,
                new UtubotScreenState.Detail("Game of Thrones", "2011", 2, 5));

        JSONObject out = UtubotScreenState.build(UtubotScreenState.OTHER, null, null, new ArrayList<>(), null, 1, -1, -1, detail)
                .getJSONObject("detail");

        assertEquals("Game of Thrones", out.getString("title"));
        assertEquals("2011", out.getString("year"));
        assertEquals(2, out.getInt("season"));
        assertEquals(5, out.getInt("episode"));
    }

    @Test
    public void aFilmDetailWithoutAnEpisodeOmitsSeasonAndEpisode() throws Exception {
        UtubotScreenState.Extras detail = new UtubotScreenState.Extras(null, new ArrayList<UtubotScreenState.Row>(), null,
                new UtubotScreenState.Detail("The Film", "", 0, 0));

        JSONObject out = UtubotScreenState.build(UtubotScreenState.OTHER, null, null, new ArrayList<>(), null, 1, -1, -1, detail)
                .getJSONObject("detail");

        assertEquals("The Film", out.getString("title"));
        assertFalse(out.has("year"));
        assertFalse(out.has("season"));
        assertFalse(out.has("episode"));
    }

    @Test
    public void noBrowseContextLeavesTheFieldsOut() throws Exception {
        JSONObject doc = UtubotScreenState.build(UtubotScreenState.BROWSE, null, null, new ArrayList<>(), null, 1);

        assertFalse(doc.has("section"));
        assertFalse(doc.has("row"));
        assertFalse(doc.has("filter"));
        assertFalse(doc.has("detail"));
        assertFalse(doc.has("rows"));
    }

    @Test
    public void aPlayerOrAwayStateHasNoRowsKey() throws Exception {
        JSONObject player = UtubotScreenState.build(UtubotScreenState.PLAYER, null, null, new ArrayList<>(),
                new UtubotScreenState.Playback("abcdefghijk", "Clip", 1, 60, false, null), 1, -1, -1, UtubotScreenState.Extras.NONE);
        JSONObject away = UtubotScreenState.build(UtubotScreenState.AWAY, null, null, new ArrayList<>(), null, 1, -1, -1,
                UtubotScreenState.Extras.NONE);

        assertFalse(player.has("rows"));
        assertFalse(away.has("rows"));
    }

    @Test
    public void theRowsKeyIsOmittedWhenNoRowHasAValidCard() throws Exception {
        List<UtubotScreenState.Row> rows = new ArrayList<>();
        rows.add(new UtubotScreenState.Row("Empty", Collections.emptyList(), true));

        JSONObject doc = UtubotScreenState.build(UtubotScreenState.BROWSE, null, null, new ArrayList<>(), null, 1, -1, -1, extras(rows));

        assertFalse(doc.has("rows"));
        assertFalse(doc.has("row"));
    }

    @Test
    public void rowsAreCappedAtEightAndCardsAtTwelveAndTheFocusedRowIsKept() throws Exception {
        List<UtubotScreenState.Row> rows = new ArrayList<>();

        for (int r = 0; r < 12; r++) {
            rows.add(new UtubotScreenState.Row("Row " + r, youTube("r", 20), r == 10));
        }

        JSONArray out = UtubotScreenState.build(UtubotScreenState.BROWSE, null, null, new ArrayList<>(), null, 1, -1, -1, extras(rows))
                .getJSONArray("rows");

        assertEquals(UtubotScreenState.ROWS_MAX, out.length());
        boolean focusedKept = false;
        for (int i = 0; i < out.length(); i++) {
            JSONObject row = out.getJSONObject(i);
            assertEquals(UtubotScreenState.ROW_CARDS_MAX, row.getJSONArray("cards").length());
            focusedKept |= row.optBoolean("focused", false);
        }
        assertTrue(focusedKept);
    }

    @Test
    public void theFocusedCardStaysInItsRowWhenTheRowIsCut() throws Exception {
        List<UtubotScreenState.Card> cards = youTube("long", 30);
        UtubotScreenState.Card focused = cards.get(25);
        List<UtubotScreenState.Row> rows = new ArrayList<>();
        rows.add(new UtubotScreenState.Row("Long", cards, true));

        JSONObject doc = UtubotScreenState.build(UtubotScreenState.BROWSE, null, focused, cards, null, 1, -1, -1, extras(rows));

        JSONArray kept = doc.getJSONArray("rows").getJSONObject(0).getJSONArray("cards");
        assertEquals(UtubotScreenState.ROW_CARDS_MAX, kept.length());
        boolean found = false;
        for (int i = 0; i < kept.length(); i++) {
            found |= kept.getJSONObject(i).optBoolean("focused", false);
        }
        assertTrue(found);
    }

    @Test
    public void theRowsAreTrimmedUnderTheStateByteLimitAndTheFocusedRowSurvives() throws Exception {
        StringBuilder longTitle = new StringBuilder();
        for (int i = 0; i < 300; i++) {
            longTitle.append('t');
        }
        List<UtubotScreenState.Row> rows = new ArrayList<>();
        for (int r = 0; r < 8; r++) {
            List<UtubotScreenState.Card> cards = new ArrayList<>();
            for (int c = 0; c < 12; c++) {
                cards.add(new UtubotScreenState.Card(UtubotScreenState.KIND_MOVIE, "tt" + String.format("%07d", r * 100 + c),
                        longTitle.toString() + c, "https://img.example/" + longTitle + ".jpg", longTitle.toString(), -1));
            }
            rows.add(new UtubotScreenState.Row("Row " + r + " " + longTitle, cards, r == 6));
        }

        JSONObject doc = UtubotScreenState.build(UtubotScreenState.BROWSE, null, null, new ArrayList<>(), null, 1, -1, -1, extras(rows));

        assertTrue(doc.toString().getBytes("UTF-8").length <= UtubotScreenState.STATE_BYTES_MAX);
        JSONArray out = doc.getJSONArray("rows");
        assertTrue(out.length() >= 1);
        boolean focusedKept = false;
        for (int i = 0; i < out.length(); i++) {
            focusedKept |= out.getJSONObject(i).optBoolean("focused", false);
        }
        assertTrue(focusedKept);
    }

    @Test
    public void aSmallStateIsNotTrimmed() throws Exception {
        List<UtubotScreenState.Row> rows = new ArrayList<>();
        rows.add(new UtubotScreenState.Row("Only", youTube("a", 3), true));

        JSONArray out = UtubotScreenState.build(UtubotScreenState.BROWSE, null, null, new ArrayList<>(), null, 1, -1, -1, extras(rows))
                .getJSONArray("rows");

        assertEquals(1, out.length());
        assertEquals(3, out.getJSONObject(0).getJSONArray("cards").length());
    }

    @Test
    public void theSearchFilterIsClippedLikeAQuery() throws Exception {
        StringBuilder filter = new StringBuilder();
        for (int i = 0; i < 301; i++) {
            filter.append('f');
        }
        UtubotScreenState.Extras search = new UtubotScreenState.Extras(null, new ArrayList<UtubotScreenState.Row>(), filter.toString(), null);

        JSONObject doc = UtubotScreenState.build(UtubotScreenState.SEARCH, "q", null, new ArrayList<>(), null, 1, -1, -1, search);

        assertEquals(300, doc.getString("filter").length());
    }

    @Test
    public void theWholeStateCarriesTheKeysAndTypesTheServerTakes() throws Exception {
        UtubotScreenState.Card focused = new UtubotScreenState.Card(UtubotScreenState.KIND_MOVIE, "tt0111161", "Shawshank",
                "https://img.example/tt0111161.jpg", "Film", 40, "1994", 9.3);
        List<UtubotScreenState.Card> rowCards = new ArrayList<>();
        rowCards.add(focused);
        rowCards.add(new UtubotScreenState.Card(UtubotScreenState.KIND_VIDEO, "vid00000001", "A clip", null, "Channel", -1));
        List<UtubotScreenState.Row> rows = new ArrayList<>();
        rows.add(new UtubotScreenState.Row("Library", rowCards, true));
        UtubotScreenState.Extras browse = new UtubotScreenState.Extras(new UtubotScreenState.Section(28, "Films"), rows, "Films",
                new UtubotScreenState.Detail("Shawshank", "1994", 0, 0));
        List<UtubotScreenState.Card> visible = new ArrayList<>();
        visible.add(new UtubotScreenState.Card(UtubotScreenState.KIND_VIDEO, "vid00000002", "Another", null, null, -1));

        JSONObject doc = UtubotScreenState.build(UtubotScreenState.BROWSE, "shawshank", focused, visible, null, 1, 5,
                UtubotScreenState.NO_AGO, browse);

        assertKeys(doc, "screen", "query", "at", "changed_ago_ms", "focused", "visible", "section", "row", "rows", "filter",
                "detail");
        assertText(doc, "screen");
        assertText(doc, "query");
        assertText(doc, "row");
        assertText(doc, "filter");
        assertNumber(doc, "at");
        assertNumber(doc, "changed_ago_ms");
        assertTrue(doc.get("focused") instanceof JSONObject);
        assertTrue(doc.get("visible") instanceof JSONArray);
        assertTrue(doc.get("rows") instanceof JSONArray);

        JSONObject section = doc.getJSONObject("section");
        assertKeys(section, "id", "label");
        assertNumber(section, "id");
        assertText(section, "label");

        JSONObject detail = doc.getJSONObject("detail");
        assertKeys(detail, "title", "year");
        assertText(detail, "title");
        assertWholeNumber(detail, "year", 1994);

        JSONObject top = doc.getJSONObject("focused");
        assertKeys(top, "kind", "id", "title", "subtitle", "year", "rating", "progress", "thumbnail", "focused");
        assertCard(top);

        JSONObject listed = doc.getJSONArray("visible").getJSONObject(0);
        assertKeys(listed, "kind", "video_id", "id", "title");
        assertText(listed, "kind");
        assertText(listed, "video_id");
        assertText(listed, "id");
        assertText(listed, "title");

        JSONObject row = doc.getJSONArray("rows").getJSONObject(0);
        assertKeys(row, "title", "focused", "cards");
        assertText(row, "title");
        assertTrue(row.get("focused") instanceof Boolean);

        JSONObject movie = row.getJSONArray("cards").getJSONObject(0);
        assertKeys(movie, "kind", "id", "title", "subtitle", "year", "rating", "progress", "focused");
        assertCard(movie);
        assertWholeNumber(movie, "progress", 40);

        JSONObject clip = row.getJSONArray("cards").getJSONObject(1);
        assertKeys(clip, "kind", "video_id", "id", "title", "subtitle");
        assertText(clip, "kind");
        assertText(clip, "video_id");
        assertText(clip, "id");
        assertText(clip, "title");
        assertText(clip, "subtitle");
    }

    /** A card of a row or of the focus: its kind, its id and its text, its year a whole number, its rating and progress numbers */
    private static void assertCard(JSONObject card) throws JSONException {
        assertText(card, "kind");
        assertText(card, "id");
        assertText(card, "title");
        assertText(card, "subtitle");
        assertWholeNumber(card, "year", 1994);
        assertNumber(card, "rating");
        assertTrue(card.get("progress") instanceof Integer);
        assertTrue((Integer) card.get("progress") >= 0 && (Integer) card.get("progress") <= 100);
        assertTrue(card.get("focused") instanceof Boolean);
    }

    /** The key names one object of the state carries, exactly the ones the server's wire list names and no others */
    private static void assertKeys(JSONObject object, String... expected) throws JSONException {
        assertEquals(expected.length, object.length());

        for (String key : expected) {
            assertTrue(object.has(key));
        }
    }

    private static void assertText(JSONObject object, String key) throws JSONException {
        assertTrue(object.get(key) instanceof String);
    }

    private static void assertNumber(JSONObject object, String key) throws JSONException {
        assertTrue(object.get(key) instanceof Number);
    }

    private static void assertWholeNumber(JSONObject object, String key, int expected) throws JSONException {
        assertTrue(object.get(key) instanceof Integer);
        assertEquals(expected, object.getInt(key));
    }
}
