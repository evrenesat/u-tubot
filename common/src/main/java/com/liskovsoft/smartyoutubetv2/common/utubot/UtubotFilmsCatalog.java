package com.liskovsoft.smartyoutubetv2.common.utubot;

import androidx.annotation.Nullable;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.IOException;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.TimeUnit;

import okhttp3.OkHttpClient;
import okhttp3.Request;
import okhttp3.Response;

/**
 * The titles the films screens browse: a Stremio catalogue addon (Cinemeta by default) answers lists ({@code /catalog/{type}/{id}.json}), and the details of one title ({@code /meta/{type}/{id}.json}). No stream address
 * or key passes through here.
 */
public class UtubotFilmsCatalog {
    public static final String DEFAULT_URL = "https://v3-cinemeta.strem.io";
    public static final String POPULAR = "top";
    public static final String TRENDING = "year";
    private static final int TIMEOUT_MS = 20_000;
    /** A runtime past this is junk, not a long film: read as unknown (the same bound the server's `_runtime_min` uses) */
    static final int MAX_RUNTIME_MIN = 100_000;

    private final String mBaseUrl;

    public UtubotFilmsCatalog(@Nullable String baseUrl) {
        String url = baseUrl == null ? "" : baseUrl.trim();
        mBaseUrl = url.isEmpty() ? DEFAULT_URL : url.endsWith("/") ? url.substring(0, url.length() - 1) : url;
    }

    /** One title of a list */
    public static final class Item {
        public final String type;
        public final String id;
        public final String name;
        public final String year;
        public final String poster;
        public final String background;
        public final String rating;
        public final String runtime;
        public final String plot;
        public final List<Episode> episodes;
        public final List<String> genres;
        public final List<String> cast;
        public final List<String> director;
        public final List<String> writer;

        public Item(String type, String id, String name, String year, String poster, String background, String rating, String runtime, String plot,
                    List<Episode> episodes) {
            this(type, id, name, year, poster, background, rating, runtime, plot, episodes,
                    java.util.Collections.emptyList(), java.util.Collections.emptyList(),
                    java.util.Collections.emptyList(), java.util.Collections.emptyList());
        }

        public Item(String type, String id, String name, String year, String poster, String background, String rating, String runtime, String plot,
                    List<Episode> episodes, List<String> genres, List<String> cast, List<String> director, List<String> writer) {
            this.type = type;
            this.id = id;
            this.name = name;
            this.year = year;
            this.poster = poster;
            this.background = background;
            this.rating = rating;
            this.runtime = runtime;
            this.plot = plot;
            this.episodes = episodes;
            this.genres = genres == null ? java.util.Collections.emptyList() : genres;
            this.cast = cast == null ? java.util.Collections.emptyList() : cast;
            this.director = director == null ? java.util.Collections.emptyList() : director;
            this.writer = writer == null ? java.util.Collections.emptyList() : writer;
        }

        public boolean isSeries() {
            return UtubotRealDebridClient.TYPE_SERIES.equals(type);
        }

        /** The line under the title: year, runtime, rating */
        public String facts() {
            return facts(null);
        }

        /**
         * The same line with the IMDb score of the server ({@link UtubotFilmRatings.Score}) when it has one, and
         * the catalogue's own otherwise: one IMDb score is shown, never two that may disagree.
         */
        public String facts(@Nullable UtubotFilmRatings.Score score) {
            StringBuilder text = new StringBuilder();
            append(text, year);
            append(text, runtime);
            append(text, score != null && !score.imdbText().isEmpty() ? score.imdbText()
                    : rating.isEmpty() ? "" : "IMDb " + rating);

            return text.toString();
        }

        private static void append(StringBuilder text, String part) {
            if (!part.isEmpty()) {
                text.append(text.length() > 0 ? "  |  " : "").append(part);
            }
        }
    }

    /** One episode of a series */
    public static final class Episode {
        public final int season;
        public final int number;
        public final String title;
        /** When it first aired (epoch ms), 0 when the catalogue does not say */
        public final long releasedMs;
        /** A short synopsis of this episode, "" when the catalogue has none */
        public final String synopsis;
        /** The episode's own IMDb id, "" when the catalogue has none */
        public final String imdbId;
        /** Its runtime in minutes, 0 when the catalogue does not say */
        public final int runtimeMin;
        /** A still image of this episode, "" when the catalogue has none */
        public final String still;

        public Episode(int season, int number, String title) {
            this(season, number, title, 0);
        }

        public Episode(int season, int number, String title, long releasedMs) {
            this(season, number, title, releasedMs, "", "", 0, "");
        }

        public Episode(int season, int number, String title, long releasedMs, String synopsis, String imdbId, int runtimeMin, String still) {
            this.season = season;
            this.number = number;
            this.title = title;
            this.releasedMs = releasedMs;
            this.synopsis = synopsis == null ? "" : synopsis;
            this.imdbId = imdbId == null ? "" : imdbId;
            this.runtimeMin = runtimeMin;
            this.still = still == null ? "" : still;
        }

        /** An episode with no known air date counts as aired */
        public boolean isAired(long now) {
            return releasedMs <= 0 || releasedMs <= now;
        }

        /** The title without a leading "Episode N:" (the card already says "EN"); empty when nothing else is left */
        public String shortTitle() {
            String text = title == null ? "" : title.replaceFirst("(?i)^\\s*episode\\s*\\d+\\s*[:.\\-\u2013]?\\s*", "").trim();

            return text;
        }

        /** The Stremio id of the episode's streams, e.g. tt0944947:1:2 */
        public String videoId(String seriesId) {
            return seriesId + ":" + season + ":" + number;
        }

        /** A date as "Jan 3, 2026" (the screen shows it as is), "" when the date is missing or unreadable. The catalogue's dates are
         * midnight UTC, so the format is UTC too: on a device west of it the day would otherwise read one day earlier. */
        public String airDate() {
            if (releasedMs <= 0) {
                return "";
            }

            java.text.SimpleDateFormat format = new java.text.SimpleDateFormat("MMM d, yyyy", java.util.Locale.US);
            format.setTimeZone(java.util.TimeZone.getTimeZone("UTC"));

            return format.format(new java.util.Date(releasedMs));
        }

        /** The runtime as "45 min", "" when unknown */
        public String runtime() {
            return runtimeMin > 0 ? runtimeMin + " min" : "";
        }

        /** An https address the screen may load on its own; "" for anything else (an http address is not loaded, and an address that
         * is not a readable web address at all is dropped here rather than thrown: one bad still must not cost the episode list) */
        public static String httpsOnly(@Nullable String address) {
            if (address == null || !address.toLowerCase(java.util.Locale.US).startsWith("https://")) {
                return "";
            }

            java.net.URI uri;

            try {
                uri = java.net.URI.create(address);
            } catch (IllegalArgumentException e) {
                return "";
            }

            return uri.getHost() != null && !uri.getHost().isEmpty() ? address : "";
        }
    }

    public List<Item> list(String type, String catalog) throws IOException {
        return parseList(get("/catalog/" + type + "/" + catalog + ".json"), type);
    }

    public Item meta(String type, String id) throws IOException {
        try {
            JSONObject meta = new JSONObject(get("/meta/" + type + "/" + id + ".json")).optJSONObject("meta");

            if (meta == null) {
                throw new IOException("The catalogue has no such title");
            }

            return parseItem(meta, type);
        } catch (JSONException e) {
            throw new IOException("The catalogue answer is not readable");
        }
    }

    private String get(String path) throws IOException {
        OkHttpClient client = new OkHttpClient.Builder()
                .connectTimeout(TIMEOUT_MS, TimeUnit.MILLISECONDS)
                .readTimeout(TIMEOUT_MS, TimeUnit.MILLISECONDS)
                .build();

        Request request;

        try {
            request = new Request.Builder().url(mBaseUrl + path).get().build();
        } catch (IllegalArgumentException e) {
            UtubotFilmLog.failed("catalogue call", null, e);
            throw new IOException("The catalogue address is not a valid web address");
        }

        try (Response response = client.newCall(request).execute()) {
            if (!response.isSuccessful()) {
                throw new IOException("The catalogue returned HTTP " + response.code());
            }

            return response.body() != null ? response.body().string() : "";
        } catch (IOException e) {
            UtubotFilmLog.failed("catalogue call", path.replaceAll("^(/[a-z]+/[a-z]+).*$", "$1"), e);
            throw e;
        }
    }

    static List<Item> parseList(String body, String type) throws IOException {
        List<Item> items = new ArrayList<>();

        try {
            JSONArray metas = new JSONObject(body).optJSONArray("metas");

            for (int i = 0; metas != null && i < metas.length(); i++) {
                Item item = parseItem(metas.getJSONObject(i), type);

                if (!item.id.isEmpty() && !item.name.isEmpty()) {
                    items.add(item);
                }
            }
        } catch (JSONException e) {
            throw new IOException("The catalogue answer is not readable");
        }

        return items;
    }

    static Item parseItem(JSONObject meta, String fallbackType) {
        String year = text(meta, "year");

        if (year.isEmpty()) {
            year = text(meta, "releaseInfo");
        }

        List<Episode> episodes = new ArrayList<>();
        JSONArray videos = meta.optJSONArray("videos");

        for (int i = 0; videos != null && i < videos.length(); i++) {
            JSONObject video = videos.optJSONObject(i);
            int season = video == null ? 0 : video.optInt("season", 0);
            int number = video == null ? 0 : video.optInt("episode", video.optInt("number", 0));

            if (season > 0 && number > 0) {
                episodes.add(new Episode(season, number, text(video, "title", "name"),
                        parseDate(text(video, "released")), text(video, "description", "overview"),
                        text(video, "imdb_id"), runtimeMinutes(video.opt("runtime")),
                        Episode.httpsOnly(text(video, "thumb", "thumbnail"))));
            }
        }

        String type = text(meta, "type");

        return new Item(type.isEmpty() ? fallbackType : type, text(meta, "id"), text(meta, "name"), year,
                text(meta, "poster"), text(meta, "background"), text(meta, "imdbRating"),
                runtimeText(text(meta, "runtime")), text(meta, "description"), episodes,
                names(meta, "genres", "genre"), names(meta, "cast"), names(meta, "director"), names(meta, "writer"));
    }

    /** A list of names from the catalogue: entries are strings or objects with a {@code name}; empty entries are dropped */
    private static List<String> names(JSONObject object, String... keys) {
        List<String> names = new ArrayList<>();

        for (String key : keys) {
            if (!object.has(key) || object.isNull(key)) {
                continue;
            }

            Object value = object.opt(key);

            if (value instanceof JSONArray) {
                JSONArray array = (JSONArray) value;

                for (int i = 0; i < array.length(); i++) {
                    addName(names, array.opt(i));
                }
            } else {
                addName(names, value);
            }
        }

        return names;
    }

    private static void addName(List<String> names, Object value) {
        String name = "";

        if (value instanceof String) {
            name = ((String) value).trim();
        } else if (value instanceof JSONObject) {
            name = text((JSONObject) value, "name").trim();
        }

        if (!name.isEmpty()) {
            names.add(name);
        }
    }

    /** The first of the given keys the object carries as a string, "" when it carries none of them. A key that is there with JSON
     * `null` counts as missing: `optString` answers the word "null" for it and the screen would show that word. */
    private static String text(JSONObject object, String... keys) {
        for (String key : keys) {
            if (object.has(key) && !object.isNull(key)) {
                return object.optString(key, "");
            }
        }

        return "";
    }

    /** An ISO date or date-time ("2026-03-01", "2026-03-01T00:00:00.000Z") in epoch ms, 0 when it is missing or unreadable */
    static long parseDate(@Nullable String text) {
        if (text == null || text.length() < 10) {
            return 0;
        }

        try {
            java.text.SimpleDateFormat format = new java.text.SimpleDateFormat("yyyy-MM-dd", java.util.Locale.US);
            format.setTimeZone(java.util.TimeZone.getTimeZone("UTC"));

            return format.parse(text.substring(0, 10)).getTime();
        } catch (java.text.ParseException e) {
            return 0;
        }
    }

    /** The runtime of a catalogue video in whole minutes: "45", 45, "45 min", "90 minutes", "1h 5min", "1 hr 5 min",
     * "2 hours 5 minutes" and "1h 5min 30s" work, 0 when it says nothing readable. The server's `_runtime_min` reads the same
     * shapes; a runtime past {@link #MAX_RUNTIME_MIN} minutes is junk and reads as nothing (0) here and None there. */
    static int runtimeMinutes(@Nullable Object value) {
        if (value instanceof Number) {
            double minutes = ((Number) value).doubleValue();

            return minutes > 0 && minutes <= MAX_RUNTIME_MIN ? (int) minutes : 0;
        }

        String text = value == null ? "" : value.toString().trim().toLowerCase(java.util.Locale.US);

        if (text.isEmpty()) {
            return 0;
        }

        // at most 9 digits per field, so a long digit string cannot overflow the parse and cost the whole episode list
        java.util.regex.Matcher hours = java.util.regex.Pattern.compile("(\\d{1,9})\\s*h").matcher(text);
        java.util.regex.Matcher mins = java.util.regex.Pattern.compile("(\\d{1,9})\\s*m(?:in)?").matcher(text);
        boolean hasHours = hours.find();
        boolean hasMins = mins.find();

        if (!hasHours && !hasMins) {
            if (!text.matches("\\d{1,9}")) {
                return 0;
            }

            int bare = Integer.parseInt(text);

            return bare <= MAX_RUNTIME_MIN ? bare : 0;
        }

        long total = (hasHours ? Long.parseLong(hours.group(1)) : 0) * 60 + (hasMins ? Long.parseLong(mins.group(1)) : 0);

        return total <= MAX_RUNTIME_MIN ? (int) total : 0;
    }

    /** "148 min" or "2h 28min" as the catalogue gives it, kept as is; empty when unknown */
    private static String runtimeText(String text) {
        return text == null ? "" : text.trim();
    }

    /** The runtime of {@link #runtimeText} in milliseconds: "148 min", "2h 28min" and a bare "148" work, 0 when it says nothing readable */
    public static long runtimeMs(@Nullable String text) {
        if (text == null) {
            return 0;
        }

        long hours = firstNumber(text, "(\\d+)\\s*h");
        long minutes = firstNumber(text, "(\\d+)\\s*m");

        if (hours == 0 && minutes == 0) {
            minutes = firstNumber(text, "^\\s*(\\d+)\\s*$");
        }

        return TimeUnit.HOURS.toMillis(hours) + TimeUnit.MINUTES.toMillis(minutes);
    }

    private static long firstNumber(String text, String pattern) {
        java.util.regex.Matcher matcher = java.util.regex.Pattern.compile(pattern).matcher(text);

        return matcher.find() ? Long.parseLong(matcher.group(1)) : 0;
    }

    /** The seasons of an episode list, in order and without repeats */
    public static List<Integer> seasons(List<Episode> episodes) {
        List<Integer> seasons = new ArrayList<>();

        for (Episode episode : episodes) {
            if (!seasons.contains(episode.season)) {
                seasons.add(episode.season);
            }
        }

        java.util.Collections.sort(seasons);

        return seasons;
    }

    public static List<Episode> episodesOf(List<Episode> episodes, int season) {
        List<Episode> result = new ArrayList<>();

        for (Episode episode : episodes) {
            if (episode.season == season) {
                result.add(episode);
            }
        }

        java.util.Collections.sort(result, (a, b) -> Integer.compare(a.number, b.number));

        return result;
    }

    /**
     * The episode the details screen opens on: the first aired one the viewer has not finished, in season and episode order. When every
     * aired episode is finished (or none has aired) it is the first episode, never an episode that has not aired.
     */
    public interface Watched {
        boolean isWatched(Episode episode);
    }

    @Nullable
    public static Episode firstUnwatched(List<Episode> episodes, long now, Watched watched) {
        Episode first = null;

        for (int season : seasons(episodes)) {
            for (Episode episode : episodesOf(episodes, season)) {
                if (first == null) {
                    first = episode;
                }

                if (episode.isAired(now) && !watched.isWatched(episode)) {
                    return episode;
                }
            }
        }

        return first;
    }

    /** The episode before or after the given one (season and number), in the order of the list; null when there is none */
    @Nullable
    public static Episode neighborEpisode(List<Episode> episodes, int season, int number, boolean next) {
        List<Episode> ordered = new ArrayList<>(episodes);

        java.util.Collections.sort(ordered, (a, b) -> Integer.compare(a.season, b.season) == 0
                ? Integer.compare(a.number, b.number)
                : Integer.compare(a.season, b.season));

        int index = -1;

        for (int i = 0; i < ordered.size(); i++) {
            if (ordered.get(i).season == season && ordered.get(i).number == number) {
                index = i;
                break;
            }
        }

        if (index < 0) {
            return null;
        }

        int target = next ? index + 1 : index - 1;

        return target >= 0 && target < ordered.size() ? ordered.get(target) : null;
    }
}
