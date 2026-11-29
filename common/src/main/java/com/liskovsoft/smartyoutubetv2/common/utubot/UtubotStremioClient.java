package com.liskovsoft.smartyoutubetv2.common.utubot;

import androidx.annotation.Nullable;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.IOException;
import java.net.Proxy;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.TimeUnit;

import okhttp3.ConnectionPool;
import okhttp3.Dns;
import okhttp3.HttpUrl;
import okhttp3.OkHttpClient;
import okhttp3.Request;
import okhttp3.RequestBody;
import okhttp3.Response;

/**
 * The u·tubot backend's Stremio endpoints for the films watch: whether the owner's Stremio
 * account is connected ({@link #status}), the mapped library ({@link #importLibrary}) and the
 * home catalogs of the installed add-ons ({@link #catalogs}, {@link #catalogPage}). The Stremio
 * auth key never passes through here: the server logs in with it and returns only the mapped
 * titles and rows, in the owner's Stremio order.
 */
public class UtubotStremioClient {
    public static final String TYPE_MOVIE = "movie";
    public static final String TYPE_SERIES = "series";
    private static final String LIBRARY_PATH = "/v1/films/library";
    private static final String CATALOGS_PATH = "/v1/films/catalogs";
    private static final String CATALOGS_PAGE_PATH = "/v1/films/catalogs/page";
    private static final String API_PREFIX = "/v1/films/stremio";
    private static final int TIMEOUT_MS = 20_000;
    private static final int POOL_MAX_IDLE = 5;
    private static final int POOL_KEEP_ALIVE_SEC = 30;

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

    /** The home catalogs of the installed add-ons, in the owner's Stremio order; reads Stremio when due */
    public CatalogsResult catalogs() throws IOException {
        return catalogs(false);
    }

    /** The kept catalogs, with {@code refresh} asking the server to read the add-ons again now */
    public CatalogsResult catalogs(boolean refresh) throws IOException {
        HttpUrl url = url(CATALOGS_PATH);

        if (refresh) {
            url = url.newBuilder().addQueryParameter("refresh", "1").build();
        }

        return parseCatalogs(send(new Request.Builder().url(url).get().build()));
    }

    /** One later page of a catalog row the server kept; the caller names the row, never its address */
    public CatalogPage catalogPage(String key, int skip) throws IOException {
        HttpUrl url = url(CATALOGS_PAGE_PATH).newBuilder()
                .addQueryParameter("key", key == null ? "" : key)
                .addQueryParameter("skip", String.valueOf(Math.max(0, skip)))
                .build();

        return parseCatalogPage(send(new Request.Builder().url(url).get().build()));
    }

    private HttpUrl url(String path) throws IOException {
        HttpUrl url = HttpUrl.parse(mBaseUrl + path);

        if (url == null) {
            throw new IOException("The backend address is not a valid web address");
        }

        return url;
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

    private CatalogsResult parseCatalogs(String body) throws IOException {
        List<CatalogRow> rows = new ArrayList<>();

        try {
            JSONObject root = new JSONObject(body);
            JSONArray list = root.optJSONArray("rows");

            if (list != null) {
                for (int i = 0; i < list.length(); i++) {
                    rows.add(parseRow(list.getJSONObject(i)));
                }
            }

            return new CatalogsResult(root.optBoolean("connected", false), root.optLong("synced_at", 0), rows);
        } catch (JSONException e) {
            throw new IOException("The backend answer is not readable");
        }
    }

    private CatalogRow parseRow(JSONObject row) {
        List<CatalogItem> items = new ArrayList<>();
        JSONArray list = row.optJSONArray("items");

        if (list != null) {
            for (int i = 0; i < list.length(); i++) {
                JSONObject item = list.optJSONObject(i);

                if (item != null) {
                    items.add(parseCatalogItem(item));
                }
            }
        }

        return new CatalogRow(row.optString("key", ""), row.optString("addon", ""), row.optString("name", ""),
                row.optString("type", TYPE_MOVIE), row.optString("id", ""), items,
                row.optBoolean("has_more", false), row.optInt("next_skip", 0));
    }

    private CatalogPage parseCatalogPage(String body) throws IOException {
        List<CatalogItem> items = new ArrayList<>();

        try {
            JSONObject root = new JSONObject(body);
            JSONArray list = root.optJSONArray("items");

            if (list != null) {
                for (int i = 0; i < list.length(); i++) {
                    JSONObject item = list.optJSONObject(i);

                    if (item != null) {
                        items.add(parseCatalogItem(item));
                    }
                }
            }

            return new CatalogPage(items, root.optBoolean("has_more", false), root.optInt("next_skip", 0));
        } catch (JSONException e) {
            throw new IOException("The backend answer is not readable");
        }
    }

    private CatalogItem parseCatalogItem(JSONObject item) {
        return new CatalogItem(item.optString("id", ""), item.optString("type", TYPE_MOVIE),
                item.optString("name", ""), item.optString("poster", ""), item.optString("background", ""),
                item.optString("description", ""), item.optString("release_info", ""),
                item.optString("rating", ""), item.optString("runtime", ""));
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

    /** The home catalogs the server keeps, with the connection flag and the last sync time */
    public static final class CatalogsResult {
        public final boolean connected;
        public final long syncedAt;
        public final List<CatalogRow> rows;

        public CatalogsResult(boolean connected, long syncedAt, List<CatalogRow> rows) {
            this.connected = connected;
            this.syncedAt = syncedAt;
            this.rows = rows;
        }
    }

    /** One row of the home: a catalog of an installed add-on and its first page */
    public static final class CatalogRow {
        public final String key;
        public final String addon;
        public final String name;
        public final String type;
        public final String id;
        public final List<CatalogItem> items;
        public final boolean hasMore;
        /** The skip of the next page when there is one, else 0 */
        public final int nextSkip;

        public CatalogRow(String key, String addon, String name, String type, String id,
                          List<CatalogItem> items, boolean hasMore, int nextSkip) {
            this.key = key;
            this.addon = addon;
            this.name = name;
            this.type = type;
            this.id = id;
            this.items = items;
            this.hasMore = hasMore;
            this.nextSkip = nextSkip;
        }
    }

    /** One later page of a row */
    public static final class CatalogPage {
        public final List<CatalogItem> items;
        public final boolean hasMore;
        public final int nextSkip;

        public CatalogPage(List<CatalogItem> items, boolean hasMore, int nextSkip) {
            this.items = items;
            this.hasMore = hasMore;
            this.nextSkip = nextSkip;
        }
    }

    /** A mapped catalog title, ready for a films poster */
    public static final class CatalogItem {
        public final String id;
        public final String type;
        public final String name;
        public final String poster;
        public final String background;
        public final String description;
        public final String releaseInfo;
        public final String rating;
        public final String runtime;

        public CatalogItem(String id, String type, String name, String poster, String background,
                           String description, String releaseInfo, String rating, String runtime) {
            this.id = id;
            this.type = type;
            this.name = name;
            this.poster = poster;
            this.background = background;
            this.description = description;
            this.releaseInfo = releaseInfo;
            this.rating = rating;
            this.runtime = runtime;
        }

        public boolean isSeries() {
            return TYPE_SERIES.equals(type);
        }

        /** The year when the add-on gives a plain year, else its release text */
        public String year() {
            return releaseInfo.length() >= 4 ? releaseInfo.substring(0, 4) : releaseInfo;
        }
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
        public final long positionMs;
        public final boolean watched;
        public final long lastWatched;
        /** The video's length when Stremio knows it, else 0 */
        public final long durationMs;
        /** When Stremio last changed the item (epoch ms), the order of Continue watching */
        public final long mtimeMs;

        public ImportedItem(String id, String type, String titleId, String name, String poster, int season,
                            int episode, long positionMs, boolean watched, long lastWatched) {
            this(id, type, titleId, name, poster, season, episode, positionMs, watched, lastWatched, 0, 0);
        }

        public ImportedItem(String id, String type, String titleId, String name, String poster, int season,
                            int episode, long positionMs, boolean watched, long lastWatched, long durationMs,
                            long mtimeMs) {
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
