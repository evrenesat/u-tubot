package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;
import android.content.SharedPreferences;

import androidx.annotation.Nullable;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.IOException;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import java.util.TreeMap;

/**
 * The server's "Continue watching" list (`GET /v1/films/continue`, ai/CONTRACT.md "Continue watching on the server"),
 * brought to this TV after each watch progress round and kept as its copy, and drawn by the Films row
 * ({@link UtubotFilmsBrowse#libraryRows}). One refresh asks with the stored ETag: a 304 only moves the time, a
 * failure keeps the copy. A TV that never fetched an answer has no copy, and a copy older than {@link #FRESH_MS} is
 * not drawn; both leave the row to the local rule ({@link UtubotFilmsProgress#continueRow}), the offline fallback.
 */
public final class UtubotFilmsContinue {
    private static final String PREFS = "utubot_films_continue";
    private static final String KEY_BODY = "body";
    private static final String KEY_ETAG = "etag";
    private static final String KEY_FETCHED_AT = "fetched_at";
    private static final String PATH = "/films/continue";
    private static final long MINUTE_MS = 60_000L;
    /**
     * How long a copy is drawn: older than this the Films row goes back to the local rule and Stremio's own resume rows until the
     * next fetch answers, so a TV that has not reached the server for a day never shows a row it cannot confirm.
     */
    public static final long FRESH_MS = 6 * 60 * MINUTE_MS;
    /** The kinds of a card the row words differently, as the server names them; any other kind reads as an episode in progress */
    public static final String KIND_NEXT = "next";
    public static final String KIND_FINISHED_UNKNOWN = "finished_unknown";

    /** The server's side; the backend client in the app, a fake in tests */
    public interface Source {
        /** The list, or a 304 holder when the {@code ifNoneMatch} still matches the server's */
        UtubotClient.ContinueCache filmsContinue(@Nullable String ifNoneMatch) throws IOException;
    }

    /** One card of the list, as the server sends it: what to open and which episode comes up */
    public static final class Card {
        public final String titleId;
        public final String type;
        public final String name;
        public final String poster;
        /** "resume", "next" or "finished_unknown"; a kind the TV does not know is kept as sent */
        public final String kind;
        public final String id;
        public final int season;
        public final int episode;
        public final String episodeTitle;
        public final long positionMs;
        public final long durationMs;
        public final long updatedMs;
        public final String device;
        /** "episodes_unknown" on a finished_unknown card, null otherwise */
        @Nullable
        public final String reason;

        public Card(String titleId, String type, String name, String poster, String kind, String id, int season, int episode,
                    String episodeTitle, long positionMs, long durationMs, long updatedMs, String device, @Nullable String reason) {
            this.titleId = titleId;
            this.type = type;
            this.name = name;
            this.poster = poster;
            this.kind = kind;
            this.id = id;
            this.season = season;
            this.episode = episode;
            this.episodeTitle = episodeTitle;
            this.positionMs = positionMs;
            this.durationMs = durationMs;
            this.updatedMs = updatedMs;
            this.device = device;
            this.reason = reason;
        }

        /**
         * The card's line under its name, as the server's kind words it: "Next: S01E02 Title", "S01E02 finished",
         * "S01E02 - 20 min left" for an episode in progress, and a film's time left. A kind the TV does not know reads
         * as an episode in progress when it carries one, else as a film.
         */
        public String subtitle() {
            if (season <= 0) {
                return UtubotFilmsProgress.timeLeft(durationMs - positionMs);
            }

            String code = String.format(java.util.Locale.US, "S%02dE%02d", season, episode);

            if (KIND_NEXT.equals(kind)) {
                return "Next: " + code + (episodeTitle == null || episodeTitle.isEmpty() ? "" : " " + episodeTitle);
            }

            if (KIND_FINISHED_UNKNOWN.equals(kind)) {
                return code + " finished";
            }

            String left = UtubotFilmsProgress.timeLeft(durationMs - positionMs);

            return left.isEmpty() ? code : code + " - " + left;
        }

        /** The share of the progress bar: none for an episode that has not been started, else the position over the running time */
        public float share() {
            return KIND_NEXT.equals(kind) || durationMs <= 0 ? 0f : Math.min(1f, positionMs / (float) durationMs);
        }

        @Override
        public boolean equals(Object o) {
            if (this == o) {
                return true;
            }

            if (!(o instanceof Card)) {
                return false;
            }

            Card other = (Card) o;

            return season == other.season && episode == other.episode && positionMs == other.positionMs
                    && durationMs == other.durationMs && updatedMs == other.updatedMs
                    && Objects.equals(titleId, other.titleId) && Objects.equals(type, other.type)
                    && Objects.equals(name, other.name) && Objects.equals(poster, other.poster)
                    && Objects.equals(kind, other.kind) && Objects.equals(id, other.id)
                    && Objects.equals(episodeTitle, other.episodeTitle) && Objects.equals(device, other.device)
                    && Objects.equals(reason, other.reason);
        }

        @Override
        public int hashCode() {
            return Objects.hash(titleId, type, name, poster, kind, id, season, episode, episodeTitle,
                    positionMs, durationMs, updatedMs, device, reason);
        }
    }

    /**
     * The parsed answer: the cards, the progress seq it was computed from, how many titles it hides (kept only as a count),
     * the episode lists the answer carries for series (empty when it carries none), and the watched ids the server derives from
     * (a film's title id or an episode id; empty when it carries none). The lists are kept by {@link #rows} and {@link #refresh}
     * in this TV's episode cache, so the offline fallback row and episode names read the server's copy instead of fetching the
     * catalogue independently; the details screen still parses the catalogue.
     */
    public static final class Parsed {
        public final List<Card> items;
        public final long seq;
        public final int hiddenCount;
        /** The episode lists the answer carries, by series IMDb id; empty when it carries none */
        public final Map<String, List<UtubotFilmsCatalog.Episode>> episodes;
        /** The watched ids the server treats as authoritative for this answer: films' title ids and episodes' ids */
        public final Set<String> watchedIds;

        public Parsed(List<Card> items, long seq, int hiddenCount) {
            this(items, seq, hiddenCount, Collections.emptyMap(), Collections.emptySet());
        }

        public Parsed(List<Card> items, long seq, int hiddenCount, Map<String, List<UtubotFilmsCatalog.Episode>> episodes) {
            this(items, seq, hiddenCount, episodes, Collections.emptySet());
        }

        public Parsed(List<Card> items, long seq, int hiddenCount, Map<String, List<UtubotFilmsCatalog.Episode>> episodes,
                      Set<String> watchedIds) {
            this.items = items;
            this.seq = seq;
            this.hiddenCount = hiddenCount;
            this.episodes = episodes == null ? Collections.emptyMap() : episodes;
            this.watchedIds = watchedIds == null ? Collections.emptySet() : watchedIds;
        }
    }

    private final SharedPreferences mPrefs;
    private final Context mContext;

    public UtubotFilmsContinue(Context context) {
        mContext = context;
        mPrefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    /**
     * The stored copy, or null when this TV holds none or it cannot be read. A null means the Films row draws the
     * local rule (the offline fallback); an empty list is the server's answer that nothing is left to continue.
     */
    @Nullable
    public Parsed stored() {
        String body = mPrefs.getString(KEY_BODY, null);

        if (body == null) {
            return null;
        }

        try {
            return parse(body);
        } catch (JSONException e) {
            return null;
        }
    }

    /** The ETag of the stored copy, null when there is none */
    @Nullable
    public String etag() {
        return mPrefs.getString(KEY_ETAG, null);
    }

    /** When the copy was last fetched or confirmed by the server (epoch ms), 0 when never */
    public long fetchedAtMs() {
        return mPrefs.getLong(KEY_FETCHED_AT, 0);
    }

    /** This TV's copy to draw, or null when it holds none: the Films row then draws the local rule, and draws this one only while {@link #isFresh} */
    @Nullable
    public static UtubotFilmsContinue load(Context context) {
        UtubotFilmsContinue loaded = new UtubotFilmsContinue(context);

        return loaded.stored() == null ? null : loaded;
    }

    /** Whether the copy this TV holds is recent enough to draw ({@link #FRESH_MS}) */
    public boolean isFresh(long now) {
        return stored() != null && now - fetchedAtMs() <= FRESH_MS;
    }

    /**
     * The cards as the row's cards ({@link UtubotFilmsProgress.Row}), in the server's order, so the line under a poster is worded by
     * the same rule as the local one ("Next: S02E13 …", "S02E12 finished", a time left). A title this TV changed and has not sent yet
     * ({@link UtubotFilmsProgress#pending}) is taken from the local rule instead of the card, and left out when the local rule has no
     * row for it: a just-watched episode stays visible before the next sync, and a just-removed one stays out.
     */
    public List<UtubotFilmsProgress.Row> rows(UtubotFilmsProgress progress) {
        Parsed parsed = stored();
        List<UtubotFilmsProgress.Row> rows = new ArrayList<>();

        if (parsed == null) {
            return rows;
        }

        rememberEpisodes(progress, parsed, System.currentTimeMillis());

        Set<String> queued = new HashSet<>();

        for (UtubotFilmsProgress.Entry entry : progress.pending()) {
            queued.add(entry.titleId);
        }

        Map<String, UtubotFilmsProgress.Row> local = new HashMap<>();

        if (!queued.isEmpty()) {
            for (UtubotFilmsProgress.Row row : progress.continueRow(System.currentTimeMillis(), parsed.watchedIds)) {
                local.put(row.titleId, row);
            }
        }

        for (Card card : parsed.items) {
            if (queued.contains(card.titleId)) {
                UtubotFilmsProgress.Row own = local.get(card.titleId);

                if (own != null) {
                    rows.add(own);
                }

                continue;
            }

            UtubotFilmsProgress.Entry entry = new UtubotFilmsProgress.Entry(card.id, card.type, card.titleId, card.name, card.poster,
                    card.season, card.episode, card.positionMs, card.durationMs, card.updatedMs, card.device, false, 0);

            rows.add(new UtubotFilmsProgress.Row(entry, card.season, card.episode,
                    card.episodeTitle == null ? "" : card.episodeTitle, kindOf(card.kind)));
        }

        return rows;
    }

    /**
     * Stores the episode lists the answer carries in this TV's episode cache and the names of the episodes on its cards, so a
     * fallback row (no fresh copy) and episode names use the server's copy. A list the answer does not carry stays as it was.
     */
    private static void rememberEpisodes(UtubotFilmsProgress progress, Parsed parsed, long at) {
        for (Map.Entry<String, List<UtubotFilmsCatalog.Episode>> entry : parsed.episodes.entrySet()) {
            progress.rememberEpisodes(entry.getKey(), entry.getValue(), at);
        }

        for (Card card : parsed.items) {
            if (card.season > 0 && card.episode > 0 && !card.episodeTitle.isEmpty()) {
                progress.rememberEpisodeName(card.titleId, card.season, card.episode, card.episodeTitle);
            }
        }
    }

    /** The card's kind as the row's: a kind this TV does not know reads as an episode in progress, as {@link Card#subtitle()} does */
    private static UtubotFilmsProgress.RowKind kindOf(String kind) {
        if (KIND_NEXT.equals(kind)) {
            return UtubotFilmsProgress.RowKind.NEXT;
        }

        return KIND_FINISHED_UNKNOWN.equals(kind) ? UtubotFilmsProgress.RowKind.FINISHED_UNKNOWN : UtubotFilmsProgress.RowKind.RESUME;
    }

    /**
     * One refresh against the server: one request with the stored ETag, the answer kept as the copy. A 304 only moves
     * the time; a failure throws and the copy and its time stay. Blocking: call it off the main thread.
     *
     * @return true when the list changed
     */
    public boolean refresh(Source source) throws IOException {
        UtubotClient.ContinueCache cache = source.filmsContinue(mPrefs.getString(KEY_ETAG, null));

        if (cache.notModified) {
            mPrefs.edit().putLong(KEY_FETCHED_AT, System.currentTimeMillis()).apply();

            Parsed kept = stored();

            if (kept != null) {
                rememberEpisodes(new UtubotFilmsProgress(mContext), kept, System.currentTimeMillis());
            }

            return false;
        }

        Parsed parsed;

        try {
            parsed = parse(cache.body);
        } catch (JSONException e) {
            throw new IOException("The continue answer is not readable");
        }

        Parsed before = stored();
        boolean changed = !parsed.items.equals(before == null ? Collections.emptyList() : before.items);
        SharedPreferences.Editor editor = mPrefs.edit()
                .putString(KEY_BODY, cache.body)
                .putLong(KEY_FETCHED_AT, System.currentTimeMillis());

        if (cache.etag != null) {
            editor.putString(KEY_ETAG, cache.etag);
        }

        editor.apply();
        rememberEpisodes(new UtubotFilmsProgress(mContext), parsed, System.currentTimeMillis());

        return changed;
    }

    /**
     * The refresh for the films rounds: nothing when the app is not paired; a failure is logged (tag {@code UtubotFilms})
     * and keeps the stored copy, so the next round tries again.
     *
     * @return true when the list changed
     */
    public static boolean refreshInApp(Context context) {
        UtubotSettings settings = UtubotSettings.instance(context);

        if (settings.getUrl().isEmpty()) {
            return false;
        }

        UtubotClient client = new UtubotClient(settings.getUrl(), settings.getToken()).quiet();

        try {
            return new UtubotFilmsContinue(context).refresh(client::filmsContinue);
        } catch (IOException e) {
            UtubotFilmLog.failed("continue list", PATH, e);

            return false;
        }
    }

    /**
     * The answer of `GET /v1/films/continue`; unknown keys are ignored and {@code hidden} is kept only as a count. Episode
     * lists carried by the answer (top level or on a series card) are parsed as well, so the TV's episode cache follows the
     * server's copy instead of fetching the catalogue on its own.
     */
    public static Parsed parse(String body) throws JSONException {
        JSONObject root = new JSONObject(body);
        JSONArray items = root.optJSONArray("items");
        List<Card> cards = new ArrayList<>();
        Map<String, List<UtubotFilmsCatalog.Episode>> episodes = new TreeMap<>();

        collectEpisodes(root.opt("episodes"), episodes);
        collectEpisodes(root.opt("episode_list"), episodes);
        collectEpisodes(root.opt("episode_lists"), episodes);

        for (int i = 0; items != null && i < items.length(); i++) {
            JSONObject o = items.getJSONObject(i);
            Card card = new Card(o.optString("title_id", ""), o.optString("type", ""), o.optString("name", ""),
                    o.optString("poster", ""), o.optString("kind", ""), o.optString("id", ""), o.optInt("season", 0),
                    o.optInt("episode", 0), o.optString("episode_title", ""), o.optLong("position_ms", 0),
                    o.optLong("duration_ms", 0), o.optLong("updated_ms", 0), o.optString("device", ""),
                    o.isNull("reason") ? null : o.optString("reason", ""));
            cards.add(card);

            collectEpisodes(o.opt("episodes"), episodes, card.titleId);
            collectEpisodes(o.opt("episode_list"), episodes, card.titleId);
            collectEpisodes(o.opt("episode_lists"), episodes, card.titleId);
        }

        JSONArray hidden = root.optJSONArray("hidden");
        Set<String> watchedIds = new HashSet<>();
        collectWatchedIds(root.opt("watched_ids"), watchedIds);
        collectWatchedIds(root.opt("watchedIds"), watchedIds);

        return new Parsed(cards, root.optLong("seq", 0), hidden == null ? 0 : hidden.length(), episodes, watchedIds);
    }

    /** Reads the server's watched ids, as a flat array of film title ids and episode ids or a title-keyed object */
    private static void collectWatchedIds(Object holder, Set<String> watchedIds) {
        if (holder instanceof JSONArray) {
            JSONArray array = (JSONArray) holder;

            for (int i = 0; i < array.length(); i++) {
                Object value = array.opt(i);

                if (value instanceof String) {
                    String id = (String) value;

                    if (!id.isEmpty()) {
                        watchedIds.add(id);
                    }
                }
            }

            return;
        }

        if (holder instanceof JSONObject) {
            JSONObject object = (JSONObject) holder;
            java.util.Iterator<String> keys = object.keys();

            while (keys.hasNext()) {
                String key = keys.next();
                Object value = object.opt(key);

                if (value instanceof Boolean && (Boolean) value) {
                    watchedIds.add(key);
                } else if (value instanceof JSONArray) {
                    JSONArray episodes = (JSONArray) value;

                    for (int i = 0; i < episodes.length(); i++) {
                        Object episode = episodes.opt(i);

                        if (episode instanceof String && !((String) episode).isEmpty()) {
                            watchedIds.add((String) episode);
                        }
                    }
                }
            }
        }
    }

    /**
     * Reads episode data in the shapes a continue answer may carry: an object by series id, an array of holders with a
     * {@code title_id} and its list, or a flat episode array (grouped by {@code title_id}) when {@code fallbackTitleId} is
     * null, else an episode array of the card that carries it.
     */
    private static void collectEpisodes(Object holder, Map<String, List<UtubotFilmsCatalog.Episode>> lists) {
        collectEpisodes(holder, lists, null);
    }

    private static void collectEpisodes(Object holder, Map<String, List<UtubotFilmsCatalog.Episode>> lists, @Nullable String fallbackTitleId) {
        if (holder instanceof JSONObject) {
            JSONObject object = (JSONObject) holder;
            java.util.Iterator<String> keys = object.keys();

            while (keys.hasNext()) {
                String titleId = keys.next();
                Object value = object.opt(titleId);

                if (value instanceof JSONArray) {
                    addEpisodes(lists, titleId, (JSONArray) value);
                } else if (value instanceof JSONObject) {
                    addEpisodes(lists, titleId, ((JSONObject) value).optJSONArray("episodes"));
                }
            }

            return;
        }

        if (!(holder instanceof JSONArray)) {
            return;
        }

        JSONArray array = (JSONArray) holder;
        Map<String, List<UtubotFilmsCatalog.Episode>> grouped = new HashMap<>();
        List<UtubotFilmsCatalog.Episode> direct = new ArrayList<>();

        for (int i = 0; i < array.length(); i++) {
            Object element = array.opt(i);

            if (element instanceof JSONObject) {
                JSONObject o = (JSONObject) element;
                JSONArray nested = o.optJSONArray("episodes");

                if (nested != null) {
                    addEpisodes(lists, o.optString("title_id", fallbackTitleId == null ? "" : fallbackTitleId), nested);
                    continue;
                }

                String titleId = o.optString("title_id", o.optString("titleId", fallbackTitleId == null ? "" : fallbackTitleId));
                UtubotFilmsCatalog.Episode episode = episodeOf(o);

                if (episode != null && !titleId.isEmpty()) {
                    List<UtubotFilmsCatalog.Episode> list = grouped.get(titleId);

                    if (list == null) {
                        list = new ArrayList<>();
                        grouped.put(titleId, list);
                    }

                    list.add(episode);
                }
            } else if (fallbackTitleId != null) {
                UtubotFilmsCatalog.Episode episode = episodeOf(element);

                if (episode != null) {
                    direct.add(episode);
                }
            }
        }

        for (Map.Entry<String, List<UtubotFilmsCatalog.Episode>> entry : grouped.entrySet()) {
            if (!entry.getValue().isEmpty()) {
                lists.put(entry.getKey(), sorted(entry.getValue()));
            }
        }

        if (fallbackTitleId != null && !direct.isEmpty()) {
            addEpisodes(lists, fallbackTitleId, direct);
        }
    }

    private static void addEpisodes(Map<String, List<UtubotFilmsCatalog.Episode>> lists, String titleId, JSONArray array) {
        if (titleId == null || titleId.isEmpty() || array == null) {
            return;
        }

        List<UtubotFilmsCatalog.Episode> episodes = new ArrayList<>();

        for (int i = 0; i < array.length(); i++) {
            UtubotFilmsCatalog.Episode episode = episodeOf(array.opt(i));

            if (episode != null) {
                episodes.add(episode);
            }
        }

        addEpisodes(lists, titleId, episodes);
    }

    private static void addEpisodes(Map<String, List<UtubotFilmsCatalog.Episode>> lists, String titleId, List<UtubotFilmsCatalog.Episode> episodes) {
        if (titleId == null || titleId.isEmpty() || episodes == null || episodes.isEmpty()) {
            return;
        }

        List<UtubotFilmsCatalog.Episode> existing = lists.get(titleId);

        if (existing == null || episodes.size() > existing.size()) {
            lists.put(titleId, sorted(episodes));
        }
    }

    private static List<UtubotFilmsCatalog.Episode> sorted(List<UtubotFilmsCatalog.Episode> episodes) {
        List<UtubotFilmsCatalog.Episode> copy = new ArrayList<>(episodes);
        Collections.sort(copy, (a, b) -> a.season != b.season ? Integer.compare(a.season, b.season) : Integer.compare(a.number, b.number));

        return copy;
    }

    @Nullable
    private static UtubotFilmsCatalog.Episode episodeOf(Object value) {
        int season;
        int number;
        String title;
        long releasedMs;

        if (value instanceof JSONObject) {
            JSONObject o = (JSONObject) value;
            season = o.optInt("season", 0);
            number = o.optInt("episode", o.optInt("number", o.optInt("episode_number", 0)));
            title = o.optString("name", o.optString("title", o.optString("episode_title", "")));
            releasedMs = o.optLong("released_ms", o.optLong("released", 0));
        } else if (value instanceof JSONArray) {
            JSONArray item = (JSONArray) value;

            if (item.length() < 2) {
                return null;
            }

            season = item.optInt(0, 0);
            number = item.optInt(1, 0);
            title = item.optString(2, "");
            releasedMs = item.optLong(3, 0);
        } else {
            return null;
        }

        if (season <= 0 || number <= 0) {
            return null;
        }

        return new UtubotFilmsCatalog.Episode(season, number, title == null ? "" : title, releasedMs);
    }
}