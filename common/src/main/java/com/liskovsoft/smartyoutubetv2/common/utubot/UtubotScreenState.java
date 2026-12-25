package com.liskovsoft.smartyoutubetv2.common.utubot;

import androidx.annotation.Nullable;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.List;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * The document this TV reports as {@code POST /v1/device/screen} (ai/CONTRACT.md, "Screen state, frame and asks"): what is on screen,
 * built from what the app already knows. Pure: the reporter gathers the facts, this class only shapes them.
 */
public final class UtubotScreenState {
    public static final String BROWSE = "browse";
    public static final String SEARCH = "search";
    public static final String CHANNEL = "channel";
    public static final String PLAYER = "player";
    public static final String FILM = "film";
    public static final String SETTINGS = "settings";
    public static final String OTHER = "other";
    /** The app is not in front (its last resumed screen paused); sent once */
    public static final String AWAY = "away";
    public static final double DEFAULT_SPEED = 1.0;
    public static final int VISIBLE_MAX = 30;
    /** The browse rows sent with the state: at most this many rows, the focused one always among them */
    public static final int ROWS_MAX = 8;
    /** The cards of one browse row sent with the state; the focused card always among them */
    public static final int ROW_CARDS_MAX = 12;
    /** The cards of the screen read for the rows and the focus (a superset of what is sent) */
    public static final int SCAN_MAX = 200;
    /** The whole state the backend takes (`[screens] max_state_bytes`): the rows are trimmed to fit under it */
    public static final int STATE_BYTES_MAX = 32 * 1024;
    /** The longest id of a film, series, channel or playlist card (the backend's id limit) */
    public static final int ID_MAX_CHARS = 200;
    /** The year and rating range the backend takes for a card (ai/CONTRACT.md, "Screen state: what is being browsed") */
    public static final int CARD_YEAR_MIN = 1800;
    public static final int CARD_YEAR_MAX = 2200;
    public static final double CARD_RATING_MAX = 100;

    /** The longest a query, a title or a film name may be: the backend refuses the whole state over a longer text field */
    public static final int TEXT_MAX = 300;

    /** The youtube video id form the backend accepts; a card whose id is not this is not reported on the screen list */
    private static final Pattern YOUTUBE_ID = Pattern.compile("^[A-Za-z0-9_-]{11}$");

    /** The subtitle lines of a film sent with its state: from this many seconds before the position to this many after */
    public static final double NEAR_BEFORE_S = 20;
    public static final double NEAR_AFTER_S = 5;
    public static final int NEAR_MAX = 30;
    public static final int NEAR_TEXT_MAX = 200;

    private static final Pattern YEAR_START = Pattern.compile("^(\\d{4})");
    private static final Pattern VOICE = Pattern.compile("<v(?:\\.[^\\s>]*)?\\s+([^>]*)>");
    private static final Pattern MARKUP = Pattern.compile("<[^>]*>|\\{[^}]*\\}");
    private static final Pattern SPACES = Pattern.compile("\\s+");

    public static final String KIND_VIDEO = "video";
    public static final String KIND_MOVIE = "movie";
    public static final String KIND_SERIES = "series";
    public static final String KIND_CHANNEL = "channel";
    public static final String KIND_PLAYLIST = "playlist";

    /** A card on screen: its kind, its id (a YouTube video id, an IMDb id, a channel or playlist id), its title and what is known of it */
    public static final class Card {
        public final String kind;
        public final String videoId;
        public final String title;
        @Nullable
        public final String thumbnail;
        @Nullable
        public final String subtitle;
        /** The percent watched, -1 when it is not known */
        public final int progress;
        /** The release year as the catalogue gives it (a series may read "2011-2019"); empty when unknown */
        public final String year;
        /** The rating on the backend's 0 to 100 scale, -1 when it is not known */
        public final double rating;

        public Card(String videoId, @Nullable String title, @Nullable String thumbnail) {
            this(KIND_VIDEO, videoId, title, thumbnail, null, -1);
        }

        public Card(String kind, String videoId, @Nullable String title, @Nullable String thumbnail, @Nullable String subtitle, int progress) {
            this(kind, videoId, title, thumbnail, subtitle, progress, "", -1);
        }

        public Card(String kind, String videoId, @Nullable String title, @Nullable String thumbnail, @Nullable String subtitle, int progress,
                    @Nullable String year, double rating) {
            this.kind = kind;
            this.videoId = videoId == null ? "" : videoId;
            this.title = title == null ? "" : title;
            this.thumbnail = thumbnail;
            this.subtitle = subtitle;
            this.progress = progress;
            this.year = year == null ? "" : year;
            this.rating = rating;
        }

        boolean sameAs(@Nullable Card other) {
            return other != null && kind.equals(other.kind) && videoId.equals(other.videoId);
        }
    }

    /** A browse row on screen: its title, its cards, and whether it holds the focus */
    public static final class Row {
        public final String title;
        public final List<Card> cards;
        public final boolean focused;

        public Row(@Nullable String title, List<Card> cards, boolean focused) {
            this.title = title == null ? "" : title;
            this.cards = cards;
            this.focused = focused;
        }
    }

    /** The sidebar section the viewer is in */
    public static final class Section {
        public final int id;
        public final String label;

        public Section(int id, @Nullable String label) {
            this.id = id;
            this.label = label == null ? "" : label;
        }
    }

    /** A film or series details screen: its title, year, and the season and episode of a series (0 when none) */
    public static final class Detail {
        public final String title;
        public final String year;
        public final int season;
        public final int episode;

        public Detail(@Nullable String title, @Nullable String year, int season, int episode) {
            this.title = title == null ? "" : title;
            this.year = year == null ? "" : year;
            this.season = season;
            this.episode = episode;
        }
    }

    /** What a browse or search screen adds to its cards: the section, the rows, the search filter and a details screen */
    public static final class Extras {
        public static final Extras NONE = new Extras(null, Collections.<Row>emptyList(), null, null);
        @Nullable
        public final Section section;
        public final List<Row> rows;
        @Nullable
        public final String filter;
        @Nullable
        public final Detail detail;

        public Extras(@Nullable Section section, List<Row> rows, @Nullable String filter, @Nullable Detail detail) {
            this.section = section;
            this.rows = rows;
            this.filter = filter;
            this.detail = detail;
        }
    }

    /** One subtitle line of a film: its start in seconds and its text */
    public static final class Line {
        public final double startS;
        public final String text;

        public Line(double startS, @Nullable String text) {
            this.startS = startS;
            this.text = text == null ? "" : text;
        }
    }

    /** The playing video (or film): position and duration in seconds, the paused state */
    public static final class Playback {
        @Nullable
        public final String videoId;
        @Nullable
        public final String title;
        public final double positionS;
        public final double durationS;
        public final boolean paused;
        @Nullable
        public final UtubotFilmPlay film;
        /** The playback speed (1.0 is normal) */
        public final double speed;
        /** The film's subtitle lines read so far (any order); empty when none */
        public final List<Line> subtitles;
        /** The video that plays next on the app's own playlist; null when it is not known (a film never carries one) */
        @Nullable
        public final Card next;

        public Playback(@Nullable String videoId, @Nullable String title, double positionS, double durationS, boolean paused,
                        @Nullable UtubotFilmPlay film) {
            this(videoId, title, positionS, durationS, paused, film, DEFAULT_SPEED);
        }

        public Playback(@Nullable String videoId, @Nullable String title, double positionS, double durationS, boolean paused,
                        @Nullable UtubotFilmPlay film, double speed) {
            this(videoId, title, positionS, durationS, paused, film, speed, Collections.<Line>emptyList(), null);
        }

        private Playback(@Nullable String videoId, @Nullable String title, double positionS, double durationS, boolean paused,
                         @Nullable UtubotFilmPlay film, double speed, List<Line> subtitles, @Nullable Card next) {
            this.videoId = videoId;
            this.title = title;
            this.positionS = Math.max(0, positionS);
            this.durationS = Math.max(0, durationS);
            this.paused = paused;
            this.film = film;
            this.speed = speed > 0 ? speed : DEFAULT_SPEED;
            this.subtitles = subtitles;
            this.next = next;
        }

        public Playback at(double positionS, double durationS, boolean paused) {
            return new Playback(videoId, title, positionS, durationS, paused, film, speed, subtitles, next);
        }

        public Playback at(double positionS, double durationS, boolean paused, double speed) {
            return new Playback(videoId, title, positionS, durationS, paused, film, speed, subtitles, next);
        }

        public Playback withSubtitles(List<Line> lines) {
            return new Playback(videoId, title, positionS, durationS, paused, film, speed, lines, next);
        }

        public Playback withNext(@Nullable Card next) {
            return new Playback(videoId, title, positionS, durationS, paused, film, speed, subtitles, next);
        }
    }

    private UtubotScreenState() {
    }

    /** What is sent when the share setting is off: one screen, nothing else */
    public static JSONObject off() {
        JSONObject doc = new JSONObject();

        try {
            doc.put("screen", OTHER);
        } catch (JSONException e) {
            // A constant key: nothing here can fail
        }

        return doc;
    }

    /**
     * @param screen one of the kinds above
     * @param query the search text on a search screen, else null
     * @param focused the card in focus, else null
     * @param visible the cards on screen; at most {@link #VISIBLE_MAX} are kept
     * @param playback the player's facts when the player (or a film) is up, else null
     * @param atS the time of the state in seconds since the epoch
     */
    public static JSONObject build(String screen, @Nullable String query, @Nullable Card focused, List<Card> visible,
                                   @Nullable Playback playback, double atS) {
        return build(screen, query, focused, visible, playback, atS, NO_AGO, NO_AGO);
    }

    /** No elapsed time to report: the field is left out and the backend assumes its default */
    public static final long NO_AGO = -1;

    /**
     * The same, with elapsed offsets (no wall clock is compared between devices): how long ago the first unsent change happened
     * and how long ago the playback position was read, both in milliseconds before this document is posted
     */
    public static JSONObject build(String screen, @Nullable String query, @Nullable Card focused, List<Card> visible,
                                   @Nullable Playback playback, double atS, long changedAgoMs, long sampledAgoMs) {
        return build(screen, query, focused, visible, playback, atS, changedAgoMs, sampledAgoMs, Extras.NONE);
    }

    /**
     * The same, with the browse context: the section, the rows and their cards, the search filter and a details screen. The rows are
     * trimmed (evenly, the focused row kept) until the document fits {@link #STATE_BYTES_MAX}.
     */
    public static JSONObject build(String screen, @Nullable String query, @Nullable Card focused, List<Card> visible,
                                   @Nullable Playback playback, double atS, long changedAgoMs, long sampledAgoMs, Extras extras) {
        JSONObject doc = new JSONObject();

        try {
            doc.put("screen", screen);
            putLimitedText(doc, "query", query);
            doc.put("at", atS);

            if (changedAgoMs >= 0) {
                doc.put("changed_ago_ms", changedAgoMs);
            }

            if (sampledAgoMs >= 0 && playback != null) {
                doc.put("sampled_ago_ms", sampledAgoMs);
            }

            Card focusedCard = isValid(focused) ? focused : null;

            if (focusedCard != null && !isRowOnly(focusedCard)) {
                doc.put("focused", card(focusedCard, true, true));
            }

            JSONArray cards = new JSONArray();

            for (Card card : visible) {
                if (cards.length() >= VISIBLE_MAX) {
                    break;
                }

                if (KIND_VIDEO.equals(card.kind) && isValid(card)) {
                    cards.put(card(card, false, card.sameAs(focusedCard)));
                }
            }

            doc.put("visible", cards);

            if (playback != null) {
                putPlayback(doc, playback);
            }

            putExtras(doc, extras, focusedCard);
        } catch (JSONException e) {
            // Only finite numbers and strings are put: nothing here can fail
        }

        return doc;
    }

    private static void putExtras(JSONObject doc, Extras extras, @Nullable Card focusedCard) throws JSONException {
        if (extras.section != null) {
            JSONObject section = new JSONObject();
            section.put("id", extras.section.id);
            putLimitedText(section, "label", extras.section.label);
            doc.put("section", section);
        }

        putLimitedText(doc, "filter", extras.filter);

        if (extras.detail != null) {
            doc.put("detail", detail(extras.detail));
        }

        for (Row row : extras.rows) {
            if (row.focused && !valid(row.cards).isEmpty()) {
                putLimitedText(doc, "row", row.title);
            }
        }

        int cards = ROW_CARDS_MAX;
        int rowsKept = ROWS_MAX;
        putRows(doc, extras.rows, focusedCard, cards, rowsKept);

        while (doc.toString().getBytes(StandardCharsets.UTF_8).length > STATE_BYTES_MAX && (cards > 1 || rowsKept > 1)) {
            if (cards > rowsKept) {
                cards--;
            } else {
                rowsKept--;
            }

            putRows(doc, extras.rows, focusedCard, cards, rowsKept);
        }
    }

    /** The rows are put only when there is one: a player or away state carries no `rows` key */
    private static void putRows(JSONObject doc, List<Row> rows, @Nullable Card focusedCard, int cardsMax, int rowsMax) throws JSONException {
        doc.remove("rows");
        JSONArray out = rows(rows, focusedCard, cardsMax, rowsMax);

        if (out.length() > 0) {
            doc.put("rows", out);
        }
    }

    private static JSONArray rows(List<Row> rows, @Nullable Card focusedCard, int cardsMax, int rowsMax) throws JSONException {
        List<Row> shown = new ArrayList<>();

        for (Row row : rows) {
            if (!valid(row.cards).isEmpty()) {
                shown.add(row);
            }
        }

        int focusedAt = -1;

        for (int i = 0; i < shown.size() && focusedAt < 0; i++) {
            if (shown.get(i).focused) {
                focusedAt = i;
            }
        }

        JSONArray out = new JSONArray();

        for (int i : window(shown.size(), focusedAt, rowsMax)) {
            Row row = shown.get(i);
            JSONObject item = new JSONObject();
            putLimitedText(item, "title", row.title);

            if (row.focused) {
                item.put("focused", true);
            }

            JSONArray cards = new JSONArray();

            for (Card card : window(valid(row.cards), focusedCard, cardsMax)) {
                cards.put(card(card, false, card.sameAs(focusedCard)));
            }

            item.put("cards", cards);
            out.put(item);
        }

        return out;
    }

    /** The indexes kept of a list of {@code size} items: the first ones, or a run around {@code at} that always holds it */
    static List<Integer> window(int size, int at, int max) {
        List<Integer> kept = new ArrayList<>();

        if (size <= max) {
            for (int i = 0; i < size; i++) {
                kept.add(i);
            }

            return kept;
        }

        int start = at < 0 ? 0 : Math.max(0, Math.min(at - max / 2, size - max));

        for (int i = start; i < start + max; i++) {
            kept.add(i);
        }

        return kept;
    }

    /** The cards that have an id the backend takes; the others are left off the row */
    private static List<Card> valid(List<Card> cards) {
        List<Card> out = new ArrayList<>();

        for (Card card : cards) {
            if (isValid(card)) {
                out.add(card);
            }
        }

        return out;
    }

    /** The cards of a row kept under the cap: the first ones, or a run around the focused card so that it stays in */
    static List<Card> window(List<Card> cards, @Nullable Card focusedCard, int cap) {
        int at = -1;

        for (int i = 0; i < cards.size() && at < 0; i++) {
            if (cards.get(i).sameAs(focusedCard)) {
                at = i;
            }
        }

        List<Card> out = new ArrayList<>();

        for (int i : window(cards.size(), at, cap)) {
            out.add(cards.get(i));
        }

        return out;
    }

    private static JSONObject detail(Detail detail) throws JSONException {
        JSONObject out = new JSONObject();
        putLimitedText(out, "title", detail.title);
        putYear(out, detail.year);

        if (detail.season > 0) {
            out.put("season", detail.season);
        }

        if (detail.episode > 0) {
            out.put("episode", detail.episode);
        }

        return out;
    }

    private static void putPlayback(JSONObject doc, Playback playback) throws JSONException {
        if (playback.film != null) {
            JSONObject film = new JSONObject();
            film.put("id", playback.film.videoId());
            putLimitedText(film, "name", playback.film.displayTitle());
            putText(film, "stream_url", playback.film.streamUrl);
            for (Map.Entry<String, Object> fact : UtubotModels.FilmMeta.of(playback.film).facts().entrySet()) {
                film.put(fact.getKey(), fact.getValue());
            }
            JSONArray near = subtitlesNear(playback.subtitles, playback.positionS);
            if (near != null) {
                film.put("subtitles_near", near);
            }
            doc.put("film", film);
        } else {
            putText(doc, "video_id", playback.videoId);
            putLimitedText(doc, "title", playback.title);
            putNext(doc, playback.next);
        }

        doc.put("position_s", playback.positionS);
        doc.put("duration_s", playback.durationS);
        doc.put("paused", playback.paused);
        doc.put("speed", playback.speed);
    }

    /** The video that plays next: sent only when its id is the youtube form the backend takes, its title limited like the other titles */
    private static void putNext(JSONObject doc, @Nullable Card next) throws JSONException {
        if (next == null || !YOUTUBE_ID.matcher(next.videoId).matches()) {
            return;
        }

        JSONObject out = new JSONObject();
        out.put("video_id", next.videoId);
        putLimitedText(out, "title", next.title);
        doc.put("next", out);
    }

    private static JSONObject card(Card card, boolean withThumbnail, boolean focused) throws JSONException {
        JSONObject out = new JSONObject();
        out.put("kind", card.kind);

        if (KIND_VIDEO.equals(card.kind)) {
            out.put("video_id", card.videoId);
        }

        out.put("id", card.videoId);
        putLimitedText(out, "title", card.title);
        putLimitedText(out, "subtitle", card.subtitle);
        putYear(out, card.year);

        if (card.rating >= 0 && card.rating <= CARD_RATING_MAX) {
            out.put("rating", card.rating);
        }

        if (card.progress >= 0) {
            out.put("progress", card.progress);
        }

        if (withThumbnail) {
            putText(out, "thumbnail", card.thumbnail);
        }

        if (focused) {
            out.put("focused", true);
        }

        return out;
    }

    /** A channel or playlist card is only ever a row card: it is not sent as the focused card */
    private static boolean isRowOnly(Card card) {
        return KIND_CHANNEL.equals(card.kind) || KIND_PLAYLIST.equals(card.kind);
    }

    /** The whole year the backend takes (1800 to 2200); the first four digits of the text, and nothing is sent when there are none */
    private static void putYear(JSONObject out, String year) throws JSONException {
        Matcher digits = YEAR_START.matcher(year);

        if (digits.find()) {
            int whole = Integer.parseInt(digits.group(1));

            if (whole >= CARD_YEAR_MIN && whole <= CARD_YEAR_MAX) {
                out.put("year", whole);
            }
        }
    }

    private static void putText(JSONObject doc, String key, @Nullable String value) throws JSONException {
        if (value != null && !value.isEmpty()) {
            doc.put(key, value);
        }
    }

    /**
     * The lines within {@link #NEAR_BEFORE_S} before the position and {@link #NEAR_AFTER_S} after it, in time order, at most
     * {@link #NEAR_MAX}; each text has its markup removed and is cut to {@link #NEAR_TEXT_MAX}. Null when none is left, so
     * the field is omitted.
     */
    @Nullable
    public static JSONArray subtitlesNear(List<Line> lines, double positionS) throws JSONException {
        List<Line> sorted = new ArrayList<>(lines);
        Collections.sort(sorted, new Comparator<Line>() {
            @Override
            public int compare(Line a, Line b) {
                return Double.compare(a.startS, b.startS);
            }
        });

        JSONArray out = new JSONArray();

        for (Line line : sorted) {
            if (out.length() >= NEAR_MAX) {
                break;
            }

            if (line.startS < positionS - NEAR_BEFORE_S || line.startS > positionS + NEAR_AFTER_S) {
                continue;
            }

            String text = clean(line.text);

            if (text.isEmpty()) {
                continue;
            }

            JSONObject cue = new JSONObject();
            cue.put("t_s", line.startS);
            cue.put("text", text);
            out.put(cue);
        }

        return out.length() == 0 ? null : out;
    }

    /** Markup stripped, white space collapsed and the text cut to {@link #NEAR_TEXT_MAX} */
    static String clean(String text) {
        String named = VOICE.matcher(text).replaceAll("$1: ");
        String plain = SPACES.matcher(MARKUP.matcher(named).replaceAll("")).replaceAll(" ").trim();
        return plain.length() > NEAR_TEXT_MAX ? plain.substring(0, NEAR_TEXT_MAX) : plain;
    }

    /** A text the backend bounds to {@link #TEXT_MAX}: clip it so one long field does not refuse the whole state */
    private static void putLimitedText(JSONObject doc, String key, @Nullable String value) throws JSONException {
        if (value == null || value.isEmpty()) {
            return;
        }

        doc.put(key, value.length() > TEXT_MAX ? value.substring(0, TEXT_MAX) : value);
    }

    /**
     * A video card needs the youtube id form the backend accepts; a film, series, channel or playlist card needs a non-empty id of
     * at most {@link #ID_MAX_CHARS} characters. Any other card is left off the screen list.
     */
    private static boolean isValid(@Nullable Card card) {
        if (card == null) {
            return false;
        }

        if (KIND_VIDEO.equals(card.kind)) {
            return YOUTUBE_ID.matcher(card.videoId).matches();
        }

        return !card.videoId.isEmpty() && card.videoId.length() <= ID_MAX_CHARS;
    }
}
