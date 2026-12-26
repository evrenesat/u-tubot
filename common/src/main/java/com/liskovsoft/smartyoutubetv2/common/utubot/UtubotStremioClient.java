package com.liskovsoft.smartyoutubetv2.common.utubot;

import androidx.annotation.Nullable;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.IOException;
import java.net.Proxy;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.TimeUnit;
import java.util.regex.Pattern;

import okhttp3.ConnectionPool;
import okhttp3.Dns;
import okhttp3.HttpUrl;
import okhttp3.OkHttpClient;
import okhttp3.Request;
import okhttp3.RequestBody;
import okhttp3.Response;

/**
 * The u·tubot backend's Stremio library endpoints for the films watch: whether the owner's Stremio
 * account is connected ({@link #status}) and, on demand, the mapped library ({@link #importLibrary}).
 * The Stremio auth key never passes through here: the server logs in with it, imports on the
 * owner's behalf, and returns only the mapped titles.
 */
public class UtubotStremioClient implements UtubotFilmStatesSync.Source, UtubotFilmRatings.Source {
    public static final String TYPE_MOVIE = "movie";
    public static final String TYPE_SERIES = "series";
    private static final String LIBRARY_PATH = "/v1/films/library";
    private static final String CATALOGS_PATH = "/v1/films/catalogs";
    private static final String CATALOG_PATH = "/v1/films/catalog";
    private static final String STATES_PATH = "/v1/films/states";
    private static final String SEARCH_PATH = "/v1/films/search";
    private static final String RATINGS_PATH = "/v1/films/ratings";
    private static final String API_PREFIX = "/v1/films/stremio";
    private static final int TIMEOUT_MS = 20_000;
    private static final int POOL_MAX_IDLE = 5;
    private static final int POOL_KEEP_ALIVE_SEC = 30;
    /** The ids one ratings call carries: the server refuses a longer list (400 "too many titles", its own max is 120) */
    private static final int RATINGS_BATCH = 100;
    /** The shortest IMDb id the ratings server takes */
    private static final int IMDB_DIGITS_MIN = 5;
    /** The longest IMDb id the ratings server takes */
    private static final int IMDB_DIGITS_MAX = 10;
    /**
     * The ids the ratings server takes and no other: its own rule is {@code ^tt\d{5,10}$} (the same bounds as
     * {@link #IMDB_DIGITS_MIN} and {@link #IMDB_DIGITS_MAX}, `ai/CONTRACT.md`, "Scores of a title"). An id outside
     * it makes the server refuse the whole call with 400 "unknown title", so one odd id would cost every title of
     * its batch its score; such an id is skipped here instead, as an unknown title is.
     */
    private static final Pattern IMDB_ID = Pattern.compile("tt\\d{" + IMDB_DIGITS_MIN + "," + IMDB_DIGITS_MAX + "}");

    private final String mBaseUrl;
    private final String mToken;

    public UtubotStremioClient(@Nullable String baseUrl, @Nullable String token) {
        mBaseUrl = stripTrailingSlash(normalize(baseUrl));
        mToken = normalize(token);
    }

    /** Whether the owner's Stremio account is connected on the backend */
    public boolean status() throws IOException {
        return parseStatus(get("/status"));
    }

    /** The catalog rows of the owner's Stremio add-ons, in Stremio's order (`GET /v1/films/catalogs`, read by the server from the account's add-on collection) */
    public List<CatalogRow> catalogs() throws IOException {
        Request request;

        try {
            request = new Request.Builder().url(mBaseUrl + CATALOGS_PATH).get().build();
        } catch (IllegalArgumentException e) {
            throw new IOException("The backend address is not a valid web address");
        }

        try {
            JSONArray rows = new JSONObject(send(request)).optJSONArray("rows");
            List<CatalogRow> result = new ArrayList<>();

            for (int i = 0; rows != null && i < rows.length(); i++) {
                JSONObject row = rows.getJSONObject(i);
                result.add(new CatalogRow(row.getString("key"), row.optString("title", ""), row.optString("addon", ""),
                        row.optBoolean("pageable", false)));
            }

            return result;
        } catch (JSONException e) {
            throw new IOException("The backend answer is not readable");
        }
    }

    /** One page of a catalog row (`GET /v1/films/catalog`): {@code skip} is how many posters the TV already has */
    public CatalogPage catalogPage(String key, int skip) throws IOException {
        HttpUrl url = HttpUrl.parse(mBaseUrl + CATALOG_PATH);

        if (url == null) {
            throw new IOException("The backend address is not a valid web address");
        }

        Request request = new Request.Builder().url(url.newBuilder().addQueryParameter("key", key)
                .addQueryParameter("skip", String.valueOf(skip)).build()).get().build();

        try {
            JSONObject root = new JSONObject(send(request));
            JSONArray items = root.optJSONArray("items");
            List<ImportedItem> posters = new ArrayList<>();

            for (int i = 0; items != null && i < items.length(); i++) {
                JSONObject item = items.getJSONObject(i);
                posters.add(new ImportedItem(item.getString("id"), item.optString("type", TYPE_MOVIE), item.getString("id"),
                        item.optString("name", ""), item.optString("poster", ""), item.optString("year", "")));
            }

            return new CatalogPage(posters, root.optBoolean("has_more", false));
        } catch (JSONException e) {
            throw new IOException("The backend answer is not readable");
        }
    }

    /**
     * The search rows of the owner's own Stremio add-ons (`GET /v1/films/search`): Movies and Series first, the better match first, then
     * other add-ons' rows, each in the add-on's own order. Null when the Stremio account is not connected.
     */
    @Nullable
    public List<SearchRow> search(String text) throws IOException {
        HttpUrl url = HttpUrl.parse(mBaseUrl + SEARCH_PATH);

        if (url == null) {
            throw new IOException("The backend address is not a valid web address");
        }

        Request request = new Request.Builder().url(url.newBuilder().addQueryParameter("q", text.trim()).build()).get().build();

        try {
            JSONObject root = new JSONObject(send(request));

            if (!root.optBoolean("connected", true)) {
                return null;
            }

            JSONArray rows = root.optJSONArray("rows");
            List<SearchRow> result = new ArrayList<>();

            for (int i = 0; rows != null && i < rows.length(); i++) {
                JSONObject row = rows.getJSONObject(i);
                JSONArray items = row.optJSONArray("items");
                List<ImportedItem> posters = new ArrayList<>();

                for (int j = 0; items != null && j < items.length(); j++) {
                    JSONObject item = items.getJSONObject(j);
                    posters.add(new ImportedItem(item.getString("id"), item.optString("type", TYPE_MOVIE), item.getString("id"),
                            item.optString("name", ""), item.optString("poster", ""), 0, 0, 0, false, 0));
                }

                result.add(new SearchRow(row.optString("title", ""), posters));
            }

            return result;
        } catch (JSONException e) {
            throw new IOException("The backend answer is not readable");
        }
    }

    /**
     * The scores of titles (`GET /v1/films/ratings`): what the server has and what it fetches, keyed by IMDb id.
     * One empty score per id when the server holds no key of its ratings service, so the screens show no score and
     * ask no more. Only the ids the server takes ({@code tt} plus {@link #IMDB_DIGITS_MIN} to {@link #IMDB_DIGITS_MAX}
     * digits) are asked, and they go in batches the server accepts, so a screen with more titles than one batch, or
     * with an add-on id among them, still gets the scores of the ones it can have.
     */
    @Override
    public Map<String, UtubotFilmRatings.Score> ratings(List<String> ids) throws IOException {
        Set<String> wanted = new LinkedHashSet<>();

        for (String id : ids) {
            if (id != null && IMDB_ID.matcher(id).matches()) {
                wanted.add(id);
            }
        }

        List<String> only = new ArrayList<>(wanted);
        Map<String, UtubotFilmRatings.Score> result = new LinkedHashMap<>();

        for (int start = 0; start < only.size(); start += RATINGS_BATCH) {
            result.putAll(ratingsBatch(only.subList(start, Math.min(start + RATINGS_BATCH, only.size()))));
        }

        return result;
    }

    private Map<String, UtubotFilmRatings.Score> ratingsBatch(List<String> ids) throws IOException {
        HttpUrl url = HttpUrl.parse(mBaseUrl + RATINGS_PATH);

        if (url == null) {
            throw new IOException("The backend address is not a valid web address");
        }

        Request request = new Request.Builder().url(url.newBuilder()
                .addQueryParameter("ids", String.join(",", ids)).build()).get().build();

        try {
            JSONObject root = new JSONObject(send(request));

            if (!root.optBoolean("enabled", false)) {
                // The server holds no key of its ratings service: the answer is kept like any other, so no screen
                // asks again on every redraw (the contract: `enabled: false` means no client asks again)
                return unnamed(ids);
            }

            JSONArray items = root.optJSONArray("items");
            Map<String, UtubotFilmRatings.Score> result = new LinkedHashMap<>();
            long now = System.currentTimeMillis();

            for (int i = 0; items != null && i < items.length(); i++) {
                JSONObject item = items.optJSONObject(i);
                String id = item == null ? "" : item.optString("id", "");

                if (!id.isEmpty()) {
                    result.put(id, UtubotFilmRatings.parse(item, now));
                }
            }

            return result;
        } catch (JSONException e) {
            throw new IOException("The backend answer is not readable");
        }
    }

    /** An answer with no score for every id asked: what the server states when it holds no key of its ratings service */
    private static Map<String, UtubotFilmRatings.Score> unnamed(List<String> ids) {
        Map<String, UtubotFilmRatings.Score> result = new LinkedHashMap<>();
        long now = System.currentTimeMillis();

        for (String id : ids) {
            result.put(id, UtubotFilmRatings.parse(null, now));
        }

        return result;
    }

    /** One row of search results: its title ("Series", "Movies", an add-on's own) and the titles in the add-on's order */
    public static final class SearchRow {
        public final String title;
        public final List<ImportedItem> items;

        public SearchRow(String title, List<ImportedItem> items) {
            this.title = title;
            this.items = items;
        }
    }

    /** One catalog row of an add-on: its key (the server's own name for it), title, the add-on and whether it has more pages */
    public static final class CatalogRow {
        public final String key;
        public final String title;
        public final String addon;
        public final boolean pageable;

        public CatalogRow(String key, String title, String addon, boolean pageable) {
            this.key = key;
            this.title = title;
            this.addon = addon;
            this.pageable = pageable;
        }
    }

    /** The posters of one page and whether more follow */
    public static final class CatalogPage {
        public final List<ImportedItem> items;
        public final boolean hasMore;

        public CatalogPage(List<ImportedItem> items, boolean hasMore) {
            this.items = items;
            this.hasMore = hasMore;
        }
    }

    /** One change of a film state to the server (`PUT /v1/films/states`); the server keeps the newest change when two disagree */
    @Override
    public void put(UtubotFilmStates.Entry change) throws IOException {
        Request request;

        try {
            JSONObject body = new JSONObject().put("title_id", change.titleId).put("state", change.state).put("on", change.on)
                    .put("type", change.type).put("name", change.name).put("poster", change.poster).put("at_ms", change.atMs)
                    .put("origin", "tv");

            if (!change.videoId.isEmpty()) {
                body.put("video_id", change.videoId);
            }

            request = new Request.Builder().url(mBaseUrl + STATES_PATH)
                    .put(RequestBody.create(body.toString(), okhttp3.MediaType.parse("application/json"))).build();
        } catch (IllegalArgumentException | JSONException e) {
            throw new IOException("The backend address is not a valid web address");
        }

        send(request);
    }

    /** The change feed of the film states after {@code since} (`GET /v1/films/states?since=`), removals included */
    @Override
    public UtubotFilmStatesSync.Feed states(long since) throws IOException {
        HttpUrl url = HttpUrl.parse(mBaseUrl + STATES_PATH);

        if (url == null) {
            throw new IOException("The backend address is not a valid web address");
        }

        Request request = new Request.Builder().url(url.newBuilder().addQueryParameter("since", String.valueOf(since)).build()).get().build();

        try {
            JSONObject root = new JSONObject(send(request));
            JSONArray list = root.optJSONArray("items");
            List<UtubotFilmStates.Entry> items = new ArrayList<>();

            for (int i = 0; list != null && i < list.length(); i++) {
                JSONObject o = list.getJSONObject(i);
                items.add(new UtubotFilmStates.Entry(o.getString("title_id"), o.optString("video_id", ""), o.getString("state"),
                        o.optBoolean("on", false), o.optLong("changed_ms", 0), o.optString("type", TYPE_MOVIE), o.optString("name", ""),
                        o.optString("poster", "")));
            }

            return new UtubotFilmStatesSync.Feed(root.optLong("seq", since), root.optBoolean("more", false), items);
        } catch (JSONException e) {
            throw new IOException("The backend answer is not readable");
        }
    }

    /** The mapped library and the counts; reads Stremio now and keeps the result on the server */
    public ImportResult importLibrary() throws IOException {
        return parseImport(post("/import"));
    }

    /** The library the server keeps (no Stremio read, unless it was never read), with Stremio's Continue watching list */
    public ImportResult library() throws IOException {
        Request request;

        try {
            request = new Request.Builder().url(mBaseUrl + LIBRARY_PATH).get().build();
        } catch (IllegalArgumentException e) {
            throw new IOException("The backend address is not a valid web address");
        }

        return parseImport(send(request));
    }

    private OkHttpClient client() {
        return new OkHttpClient.Builder()
                .proxy(Proxy.NO_PROXY)
                .dns(Dns.SYSTEM)
                .connectTimeout(TIMEOUT_MS, TimeUnit.MILLISECONDS)
                .readTimeout(TIMEOUT_MS, TimeUnit.MILLISECONDS)
                .retryOnConnectionFailure(false)
                .connectionPool(new ConnectionPool(POOL_MAX_IDLE, POOL_KEEP_ALIVE_SEC, TimeUnit.SECONDS))
                .build();
    }

    private String path(String suffix) {
        return mBaseUrl + API_PREFIX + suffix;
    }

    private String get(String suffix) throws IOException {
        Request request;

        try {
            request = new Request.Builder().url(path(suffix)).get().build();
        } catch (IllegalArgumentException e) {
            throw new IOException("The backend address is not a valid web address");
        }

        return send(request);
    }

    private String post(String suffix) throws IOException {
        Request request;

        try {
            request = new Request.Builder().url(path(suffix)).post(RequestBody.create(new byte[0], null)).build();
        } catch (IllegalArgumentException e) {
            throw new IOException("The backend address is not a valid web address");
        }

        return send(request);
    }

    private String send(Request request) throws IOException {
        if (!mToken.isEmpty()) {
            request = request.newBuilder().header("Authorization", "Bearer " + mToken).build();
        }

        try (Response response = client().newCall(request).execute()) {
            if (!response.isSuccessful()) {
                throw new IOException("The backend returned HTTP " + response.code());
            }

            return response.body() != null ? response.body().string() : "{}";
        } catch (IOException e) {
            UtubotFilmLog.failed("backend call", request.url().encodedPath(), e);

            // Transport errors quote the request address, which is the backend: say only the kind of failure.
            if (e.getMessage() != null && e.getMessage().startsWith("The backend returned")) {
                throw e;
            }

            throw new IOException("The backend could not be reached (" + e.getClass().getSimpleName() + ")");
        }
    }

    private boolean parseStatus(String body) throws IOException {
        try {
            return new JSONObject(body).optBoolean("set", false);
        } catch (JSONException e) {
            throw new IOException("The backend answer is not readable");
        }
    }

    private ImportResult parseImport(String body) throws IOException {
        List<ImportedItem> items = new ArrayList<>();

        try {
            JSONObject root = new JSONObject(body);
            JSONArray list = root.optJSONArray("items");

            if (list != null) {
                for (int i = 0; i < list.length(); i++) {
                    items.add(parseItem(list.getJSONObject(i)));
                }
            }

            List<ImportedItem> continueItems = new ArrayList<>();
            JSONArray continueList = root.optJSONArray("continue");

            if (continueList != null) {
                for (int i = 0; i < continueList.length(); i++) {
                    continueItems.add(parseItem(continueList.getJSONObject(i)));
                }
            }

            return new ImportResult(root.optInt("watchlist", 0), root.optInt("resume", 0),
                    root.optInt("watched", 0), root.optInt("unmapped", 0), items,
                    continueList != null ? continueItems : null, root.optBoolean("connected", true));
        } catch (JSONException e) {
            throw new IOException("The backend answer is not readable");
        }
    }

    private ImportedItem parseItem(JSONObject item) {
        return new ImportedItem(item.optString("id", ""), item.optString("type", TYPE_MOVIE),
                item.optString("title_id", item.optString("id", "")), item.optString("name", ""),
                item.optString("poster", ""), item.optInt("season", 0), item.optInt("episode", 0),
                item.optLong("position_ms", 0), item.optBoolean("watched", false),
                item.optLong("last_watched_ms", item.optLong("last_watched", 0)),
                item.optLong("duration_ms", 0), item.optLong("mtime_ms", 0));
    }

    private static String normalize(@Nullable String value) {
        return value == null ? "" : value.trim();
    }

    private static String stripTrailingSlash(String value) {
        return value.endsWith("/") ? value.substring(0, value.length() - 1) : value;
    }

    /** The mapped library and the counts returned by the import */
    public static final class ImportResult {
        /** The number of mapped titles (the watchlist) */
        public final int watchlistCount;
        /** The mapped titles with a resume position */
        public final int resumeCount;
        /** The mapped titles marked watched */
        public final int watchedCount;
        /** The library titles that could not be mapped to an IMDb id */
        public final int unmappedCount;
        public final List<ImportedItem> items;
        /** Stremio's own Continue watching list, newest first; null when the server did not send one */
        public final List<ImportedItem> continueItems;
        /** Whether the owner's Stremio account is connected on the server */
        public final boolean connected;

        public ImportResult(int watchlistCount, int resumeCount, int watchedCount, int unmappedCount,
                            List<ImportedItem> items) {
            this(watchlistCount, resumeCount, watchedCount, unmappedCount, items, null, true);
        }

        public ImportResult(int watchlistCount, int resumeCount, int watchedCount, int unmappedCount,
                            List<ImportedItem> items, List<ImportedItem> continueItems, boolean connected) {
            this.continueItems = continueItems;
            this.connected = connected;
            this.watchlistCount = watchlistCount;
            this.resumeCount = resumeCount;
            this.watchedCount = watchedCount;
            this.unmappedCount = unmappedCount;
            this.items = items;
        }
    }

    /** One mapped item of the owner's Stremio library, ready for the films store */
    public static final class ImportedItem {
        public final String id;
        public final String type;
        public final String titleId;
        public final String name;
        public final String poster;
        public final int season;
        public final int episode;
        /** The release year a catalogue page gives; empty when the page does not say */
        public final String year;
        public final long positionMs;
        public final boolean watched;
        public final long lastWatched;
        /** The video's length when Stremio knows it, else 0 */
        public final long durationMs;
        /** When Stremio last changed the item (epoch ms), the order of Continue watching */
        public final long mtimeMs;

        public ImportedItem(String id, String type, String titleId, String name, String poster, int season,
                            int episode, long positionMs, boolean watched, long lastWatched) {
            this(id, type, titleId, name, poster, season, episode, positionMs, watched, lastWatched, 0, 0, "");
        }

        public ImportedItem(String id, String type, String titleId, String name, String poster, int season,
                            int episode, long positionMs, boolean watched, long lastWatched, long durationMs,
                            long mtimeMs) {
            this(id, type, titleId, name, poster, season, episode, positionMs, watched, lastWatched, durationMs, mtimeMs, "");
        }

        /** A poster of a catalogue page: the title, its poster and the year the page gives (empty when it gives none) */
        public ImportedItem(String id, String type, String titleId, String name, String poster, String year) {
            this(id, type, titleId, name, poster, 0, 0, 0, false, 0, 0, 0, year);
        }

        private ImportedItem(String id, String type, String titleId, String name, String poster, int season, int episode,
                             long positionMs, boolean watched, long lastWatched, long durationMs, long mtimeMs, String year) {
            this.year = year == null ? "" : year;
            this.durationMs = durationMs;
            this.mtimeMs = mtimeMs;
            this.id = id;
            this.type = type;
            this.titleId = titleId;
            this.name = name;
            this.poster = poster;
            this.season = season;
            this.episode = episode;
            this.positionMs = positionMs;
            this.watched = watched;
            this.lastWatched = lastWatched;
        }

        /** How far into the video, 0 to 1; 0 when the length is unknown or only the next-episode marker is set */
        public float share() {
            if (durationMs <= 0 || positionMs < UtubotFilmsProgress.MIN_RESUME_MS) {
                return 0f;
            }

            return Math.min(1f, (float) positionMs / durationMs);
        }

        /** "S01E02" for an episode, empty for a film or a series with no episode known */
        public String episodeLabel() {
            return season > 0 && episode > 0 ? String.format(java.util.Locale.US, "S%02dE%02d", season, episode) : "";
        }

        /** A title-level item: a movie, or the series-level resume of a series (season 0, episode 0) */
        public boolean isTitleLevel() {
            return season == 0 && episode == 0;
        }
    }
}
