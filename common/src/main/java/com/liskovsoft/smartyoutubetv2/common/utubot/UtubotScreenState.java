package com.liskovsoft.smartyoutubetv2.common.utubot;

import androidx.annotation.Nullable;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.util.List;
import java.util.Map;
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

    /** The longest a query, a title or a film name may be: the backend refuses the whole state over a longer text field */
    public static final int TEXT_MAX = 300;

    /** The youtube video id form the backend accepts; a card whose id is not this is not reported on the screen list */
    private static final Pattern YOUTUBE_ID = Pattern.compile("^[A-Za-z0-9_-]{11}$");

    /** A card on screen: its video id and title, the thumbnail when it is known */
    public static final class Card {
        public final String videoId;
        public final String title;
        @Nullable
        public final String thumbnail;

        public Card(String videoId, @Nullable String title, @Nullable String thumbnail) {
            this.videoId = videoId == null ? "" : videoId;
            this.title = title == null ? "" : title;
            this.thumbnail = thumbnail;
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

        public Playback(@Nullable String videoId, @Nullable String title, double positionS, double durationS, boolean paused,
                        @Nullable UtubotFilmPlay film) {
            this(videoId, title, positionS, durationS, paused, film, DEFAULT_SPEED);
        }

        public Playback(@Nullable String videoId, @Nullable String title, double positionS, double durationS, boolean paused,
                        @Nullable UtubotFilmPlay film, double speed) {
            this.videoId = videoId;
            this.title = title;
            this.positionS = Math.max(0, positionS);
            this.durationS = Math.max(0, durationS);
            this.paused = paused;
            this.film = film;
            this.speed = speed > 0 ? speed : DEFAULT_SPEED;
        }

        public Playback at(double positionS, double durationS, boolean paused) {
            return new Playback(videoId, title, positionS, durationS, paused, film, speed);
        }

        public Playback at(double positionS, double durationS, boolean paused, double speed) {
            return new Playback(videoId, title, positionS, durationS, paused, film, speed);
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

            if (focused != null && isYouTubeId(focused.videoId)) {
                doc.put("focused", card(focused, true));
            }

            JSONArray cards = new JSONArray();

            for (Card card : visible) {
                if (cards.length() >= VISIBLE_MAX) {
                    break;
                }

                if (isYouTubeId(card.videoId)) {
                    cards.put(card(card, false));
                }
            }

            doc.put("visible", cards);

            if (playback != null) {
                putPlayback(doc, playback);
            }
        } catch (JSONException e) {
            // Only finite numbers and strings are put: nothing here can fail
        }

        return doc;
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
            doc.put("film", film);
        } else {
            putText(doc, "video_id", playback.videoId);
            putLimitedText(doc, "title", playback.title);
        }

        doc.put("position_s", playback.positionS);
        doc.put("duration_s", playback.durationS);
        doc.put("paused", playback.paused);
        doc.put("speed", playback.speed);
    }

    private static JSONObject card(Card card, boolean withThumbnail) throws JSONException {
        JSONObject out = new JSONObject();
        out.put("video_id", card.videoId);
        putText(out, "title", card.title);

        if (withThumbnail) {
            putText(out, "thumbnail", card.thumbnail);
        }

        return out;
    }

    private static void putText(JSONObject doc, String key, @Nullable String value) throws JSONException {
        if (value != null && !value.isEmpty()) {
            doc.put(key, value);
        }
    }

    /** A text the backend bounds to {@link #TEXT_MAX}: clip it so one long field does not refuse the whole state */
    private static void putLimitedText(JSONObject doc, String key, @Nullable String value) throws JSONException {
        if (value == null || value.isEmpty()) {
            return;
        }

        doc.put(key, value.length() > TEXT_MAX ? value.substring(0, TEXT_MAX) : value);
    }

    /** The youtube id form the backend accepts; a card without it is not a video on screen, so it is left off the list */
    private static boolean isYouTubeId(String id) {
        return id != null && YOUTUBE_ID.matcher(id).matches();
    }
}
