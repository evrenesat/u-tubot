package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;
import android.content.SharedPreferences;
import android.util.Log;

import androidx.annotation.Nullable;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.Collection;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Set;

/**
 * Where the owner stopped in each film or episode, kept on this TV: the resume position, the "watched" mark, and the "Continue watching" row.
 * One entry per playable id (a film's IMDb id, an episode's {@code tt0000000:season:episode}).
 */
public class UtubotFilmsProgress {
    /** Past this share of the running time a title counts as watched */
    public static final float WATCHED_SHARE = 0.9f;
    /** Before this the position is not worth resuming from */
    public static final long MIN_RESUME_MS = 30_000;
    /** A started earlier episode takes over the card after this much playback */
    public static final long MIN_REWATCH_MS = 5 * 60_000;
    /** Or after this share of its length */
    public static final float REWATCH_SHARE = 0.2f;
    private static final String PREFS = "utubot_films_progress";

    /** One stopped title */
    public static final class Entry {
        public final String id;
        public final String type;
        /** The film or series id the entry belongs to (the same as {@link #id} for a film) */
        public final String titleId;
        public final String name;
        public final String poster;
        public final int season;
        public final int episode;
        public final long positionMs;
        public final long durationMs;
        public final long updatedAt;
        /** The device that stopped here; "" when unknown */
        public final String device;
        /** A removal from Continue watching: kept with position 0 so it can be sent and can win over an older copy */
        public final boolean removed;
        /** The server's change-feed position; 0 for an entry that did not come from the feed */
        public final long seq;
        /** The {@link #updatedAt} of the copy this write started from; 0 when it started from nothing (sent as {@code base_updated_ms}) */
        public final long baseUpdatedAt;

        Entry(String id, String type, String titleId, String name, String poster, int season, int episode, long positionMs, long durationMs,
              long updatedAt, String device, boolean removed, long seq) {
            this(id, type, titleId, name, poster, season, episode, positionMs, durationMs, updatedAt, device, removed, seq, 0);
        }

        Entry(String id, String type, String titleId, String name, String poster, int season, int episode, long positionMs, long durationMs,
              long updatedAt, String device, boolean removed, long seq, long baseUpdatedAt) {
            this.id = id;
            this.type = type;
            this.titleId = titleId;
            this.name = name;
            this.poster = poster;
            this.season = season;
            this.episode = episode;
            this.positionMs = positionMs;
            this.durationMs = durationMs;
            this.updatedAt = updatedAt;
            this.device = device == null ? "" : device;
            this.removed = removed;
            this.seq = seq;
            this.baseUpdatedAt = baseUpdatedAt;
        }

        public boolean isWatched() {
            return durationMs > 0 && positionMs >= durationMs * WATCHED_SHARE;
        }

        /** Where to start: 0 when there is too little to resume or the title is finished */
        public long resumeMs() {
            return isWatched() || positionMs < MIN_RESUME_MS ? 0 : positionMs;
        }

        /** "40 min left", "1 h 5 min left"; empty when the running time is unknown */
        public String timeLeft() {
            return UtubotFilmsProgress.timeLeft(durationMs - positionMs);
        }

        public float share() {
            return durationMs <= 0 ? 0f : Math.min(1f, positionMs / (float) durationMs);
        }
    }

    private static final Object LOCK = new Object();
    private static final long MINUTE_MS = 60_000;
    private static final long HOUR_MINUTES = 60;

    private static final String EPISODES_PREFS = "utubot_films_episodes";
    /** When each series' episode list was stored, by IMDb id; kept apart so {@link #EPISODES_PREFS} stays the list an older build reads */
    private static final String EPISODE_TIMES_PREFS = "utubot_films_episode_times";
    private static final String EPISODE_NAMES_PREFS = "utubot_films_episode_names";
    private static final String EPISODE_REQUESTS_PREFS = "utubot_films_episode_requests";
    /** An episode list older than this is fetched again when its series is in Continue watching */
    public static final long EPISODES_FRESH_MS = 24 * 60 * MINUTE_MS;
    /** At most one episode request per title in this span, failed or not */
    public static final long EPISODE_REQUEST_GAP_MS = 10 * MINUTE_MS;
    private static final String DISMISSED_PREFS = "utubot_films_dismissed";
    private static final String SYNC_PREFS = "utubot_films_progress_sync";
    private static final String KEY_PENDING = "pending";
    private static final String KEY_SEQ = "seq";
    private static final String KEY_DISMISSALS_MIGRATED = "dismissals_migrated";
    private static final String KEY_MIGRATED = "migrated";
    private static final String KEY_RESOLVE_DUE = "resolve_due";
    private static final String BASE_PREFS = "utubot_films_progress_base";
    private static final String CONFLICT_PREFS = "utubot_films_progress_conflicts";

    private final SharedPreferences mPrefs;
    /** The episode list of each series the viewer opened, so the row can name the next episode without the network */
    private final SharedPreferences mEpisodes;
    /** When the episode list of each series was stored, by IMDb id */
    private final SharedPreferences mEpisodeTimes;
    /** The name of each episode the viewer played or found, by {@code tt0000000:season:episode} */
    private final SharedPreferences mEpisodeNames;
    /** When the episode list of each series was last requested, by IMDb id */
    private final SharedPreferences mEpisodeRequests;
    /** The titles removed from the row before watch progress moved to the server: read once, by {@link #migrateDismissals} */
    private final SharedPreferences mDismissed;
    /** The ids changed on this TV and not yet taken by the server, and the change-feed cursor */
    private final SharedPreferences mSync;
    /** The base of each id's next write: the {@code updatedAt} of the copy the viewer started from or last sent, by id */
    private final SharedPreferences mBases;
    /** The progress conflicts the server parked for this TV, until the viewer answers */
    private final SharedPreferences mConflicts;

    public UtubotFilmsProgress(Context context) {
        mPrefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        mSync = context.getSharedPreferences(SYNC_PREFS, Context.MODE_PRIVATE);
        mEpisodes = context.getSharedPreferences(EPISODES_PREFS, Context.MODE_PRIVATE);
        mEpisodeTimes = context.getSharedPreferences(EPISODE_TIMES_PREFS, Context.MODE_PRIVATE);
        mEpisodeNames = context.getSharedPreferences(EPISODE_NAMES_PREFS, Context.MODE_PRIVATE);
        mEpisodeRequests = context.getSharedPreferences(EPISODE_REQUESTS_PREFS, Context.MODE_PRIVATE);
        mDismissed = context.getSharedPreferences(DISMISSED_PREFS, Context.MODE_PRIVATE);
        mBases = context.getSharedPreferences(BASE_PREFS, Context.MODE_PRIVATE);
        mConflicts = context.getSharedPreferences(CONFLICT_PREFS, Context.MODE_PRIVATE);
        migrateDismissals();
    }

    /** The progress conflicts this TV holds for the viewer to answer */
    public UtubotProgressConflicts conflicts() {
        return new UtubotProgressConflicts(mConflicts);
    }

    /** The base of the id's next write (0 when it started from nothing) */
    public long baseOf(String id) {
        return mBases.getLong(id, 0);
    }

    /** The stored copy of the id as text: a resolve compares it before and after its request, so any local write shows */
    @Nullable
    String snapshot(String id) {
        return mPrefs.getString(id, null);
    }

    /**
     * Applies the row the server stored for a resolved conflict. The base becomes the reply's time (the server's clock, never this TV's).
     * The row is replaced unless this TV changed it after {@code before} (its {@link #snapshot} at the request); then the local change
     * stays queued. The id's conflict leaves the list.
     */
    void takeResolved(String id, @Nullable String before, Entry reply) {
        Entry local = get(id);
        boolean unsentAhead = isPending(id) && local != null && (local.removed || UtubotProgressConflicts.furthest(local, reply) == local);

        if (Objects.equals(before, snapshot(id)) && !unsentAhead) {
            try {
                mPrefs.edit().putString(id, toJson(reply).toString()).apply();
                clearPending(Collections.singletonList(id), Long.MAX_VALUE);
            } catch (JSONException e) {
                return;
            }
        }

        Entry kept = get(id);

        if (kept != null && isPending(id) && kept.updatedAt <= reply.updatedAt) {
            write(new Entry(kept.id, kept.type, kept.titleId, kept.name, kept.poster, kept.season, kept.episode, kept.positionMs, kept.durationMs,
                    reply.updatedAt + 1, "", kept.removed, 0), false);
        }

        mBases.edit().putLong(id, reply.updatedAt).apply();
        conflicts().remove(id);
        clearResolveDue(id);
    }

    /** Whether the id's local change is queued and not yet taken by the server */
    boolean isPending(String id) {
        synchronized (LOCK) {
            return pendingIds().contains(id);
        }
    }

    /** A conflict whose automatic resolve failed on the network: the next round sends it again */
    void markResolveDue(String id) {
        synchronized (LOCK) {
            Set<String> ids = readIds(KEY_RESOLVE_DUE);
            ids.add(id);
            writeIds(KEY_RESOLVE_DUE, ids);
        }
    }

    void clearResolveDue(String id) {
        synchronized (LOCK) {
            Set<String> ids = readIds(KEY_RESOLVE_DUE);

            if (ids.remove(id)) {
                writeIds(KEY_RESOLVE_DUE, ids);
            }
        }
    }

    List<String> resolveDue() {
        synchronized (LOCK) {
            return new ArrayList<>(readIds(KEY_RESOLVE_DUE));
        }
    }

    /**
     * The base is the {@code updatedAt} of the last server copy this TV received for the id. It only moves forward to a newer server value:
     * a local time never replaces it, so a write queued before another TV's change still carries the base it started from.
     */
    void setBase(String id, long serverUpdatedAt) {
        if (serverUpdatedAt > mBases.getLong(id, 0)) {
            mBases.edit().putLong(id, serverUpdatedAt).apply();
        }
    }

    /**
     * Once: every title the viewer removed before this version becomes a title-level removal, dated by the old removal and queued for the
     * server. A title with a finished mark or with progress newer than the removal keeps it; the old store is then cleared.
     */
    private void migrateDismissals() {
        if (mSync.getBoolean(KEY_DISMISSALS_MIGRATED, false)) {
            return;
        }

        for (Map.Entry<String, ?> old : mDismissed.getAll().entrySet()) {
            if (!(old.getValue() instanceof Long) || old.getKey().isEmpty()) {
                continue;
            }

            long at = (Long) old.getValue();
            Entry own = get(old.getKey());

            if ((own != null && own.isWatched()) || newerThan(old.getKey(), at)) {
                continue;
            }

            write(new Entry(old.getKey(), own == null ? "" : own.type, old.getKey(), own == null ? "" : own.name,
                    own == null ? "" : own.poster, 0, 0, 0, own == null ? 0 : own.durationMs, at, "", true, 0), true);
        }

        mDismissed.edit().clear().apply();
        mSync.edit().putBoolean(KEY_DISMISSALS_MIGRATED, true).apply();
    }

    /** Whether any stored entry of the title, its episodes included, was changed after {@code at} */
    boolean newerThan(String titleId, long at) {
        for (Entry entry : allEntries()) {
            if (titleId.equals(entry.titleId) && entry.updatedAt > at) {
                return true;
            }
        }

        return false;
    }

    /** Whether a queued removal came from the migration of the old dismissals */
    boolean isMigrated(String id) {
        synchronized (LOCK) {
            return migratedIds().contains(id);
        }
    }

    /** The episode's name this TV kept, "" when it has none */
    public String episodeName(String titleId, int season, int episode) {
        return mEpisodeNames.getString(titleId + ":" + season + ":" + episode, "");
    }

    /** Keeps an episode's name for the next time it plays; a blank name is not kept */
    public void rememberEpisodeName(String titleId, int season, int episode, String name) {
        if (name == null || name.trim().isEmpty()) {
            return;
        }

        mEpisodeNames.edit().putString(titleId + ":" + season + ":" + episode, name.trim()).apply();
    }

    /**
     * What a row card shows: {@code RESUME} an episode or film to continue, {@code NEXT} the aired, unfinished episode after a finished one,
     * {@code FINISHED_UNKNOWN} a finished episode when no list says what follows it
     */
    public enum RowKind {
        RESUME, NEXT, FINISHED_UNKNOWN
    }

    /** One card of the "Continue watching" row: what to open (the entry's title) and which episode comes up */
    public static final class Row {
        /** The title's anchor: the newest started or finished entry of the title */
        public final Entry entry;
        public final String titleId;
        public final String name;
        public final String type;
        public final String poster;
        /** The episode to open; 0 for a film */
        public final int season;
        public final int episode;
        public final String episodeTitle;
        public final RowKind kind;

        Row(Entry entry, int season, int episode, String episodeTitle, RowKind kind) {
            this.entry = entry;
            this.titleId = entry.titleId;
            this.name = entry.name;
            this.type = entry.type;
            this.poster = entry.poster;
            this.season = season;
            this.episode = episode;
            this.episodeTitle = episodeTitle;
            this.kind = kind;
        }

        /** "Next: S01E02 Title", "S01E02 finished", "S01E02 - 20 min left" or a film's time left */
        public String subtitle() {
            if (season <= 0) {
                return entry.timeLeft();
            }

            String code = String.format(java.util.Locale.US, "S%02dE%02d", season, episode);

            switch (kind) {
                case NEXT:
                    return "Next: " + code + (episodeTitle.isEmpty() ? "" : " " + episodeTitle);
                case FINISHED_UNKNOWN:
                    return code + " finished";
                default:
                    String left = entry.timeLeft();

                    return left.isEmpty() ? code : code + " - " + left;
            }
        }

        /** The share of the progress bar: none for an episode that has not been started */
        public float share() {
            return kind == RowKind.NEXT ? 0f : entry.share();
        }
    }

    /** Keeps the episode list of a series, dated now; the row uses it to find the next episode */
    public void rememberEpisodes(String titleId, List<UtubotFilmsCatalog.Episode> episodes) {
        rememberEpisodes(titleId, episodes, System.currentTimeMillis());
    }

    /** Keeps the episode list of a series, dated {@code at}; an empty list is not kept */
    public void rememberEpisodes(String titleId, List<UtubotFilmsCatalog.Episode> episodes, long at) {
        if (titleId == null || titleId.isEmpty() || episodes == null || episodes.isEmpty()) {
            return;
        }

        JSONArray list = new JSONArray();

        // The kept list carries no episode details: nothing reads them back (the details screen parses the catalogue itself)
        // and the list is never pruned, so synopsis, runtime and still would only grow the prefs
        for (UtubotFilmsCatalog.Episode episode : episodes) {
            list.put(new JSONArray().put(episode.season).put(episode.number).put(episode.title == null ? "" : episode.title)
                    .put(episode.releasedMs));
        }

        mEpisodes.edit().putString(titleId, list.toString()).apply();
        mEpisodeTimes.edit().putLong(titleId, at).apply();
    }

    /** When the series' episode list was stored, 0 when there is none (or it was stored before the time was kept) */
    public long episodesStoredAt(String titleId) {
        return storedEpisodes(titleId).at;
    }

    private List<UtubotFilmsCatalog.Episode> episodesOf(String titleId) {
        return storedEpisodes(titleId).episodes;
    }

    private StoredEpisodes storedEpisodes(String titleId) {
        List<UtubotFilmsCatalog.Episode> episodes = new ArrayList<>();
        String text = mEpisodes.getString(titleId, null);
        long at = mEpisodeTimes.getLong(titleId, 0);

        if (text == null) {
            return new StoredEpisodes(0, episodes);
        }

        try {
            JSONArray list;

            if (text.startsWith("[")) {
                list = new JSONArray(text);
            } else {
                JSONObject stored = new JSONObject(text);
                at = stored.optLong("at", 0);
                list = stored.getJSONArray("episodes");
                mEpisodes.edit().putString(titleId, list.toString()).apply();
                mEpisodeTimes.edit().putLong(titleId, at).apply();
            }

            for (int i = 0; i < list.length(); i++) {
                JSONArray item = list.getJSONArray(i);
                episodes.add(new UtubotFilmsCatalog.Episode(item.getInt(0), item.getInt(1), item.optString(2, ""), item.optLong(3, 0),
                        item.optString(4, ""), "", item.optInt(5, 0), item.optString(6, "")));
            }
        } catch (JSONException e) {
            episodes.clear();
            at = 0;
        }

        Collections.sort(episodes, (a, b) -> a.season != b.season ? Integer.compare(a.season, b.season) : Integer.compare(a.number, b.number));

        return new StoredEpisodes(at, episodes);
    }

    private static final class StoredEpisodes {
        final long at;
        final List<UtubotFilmsCatalog.Episode> episodes;

        StoredEpisodes(long at, List<UtubotFilmsCatalog.Episode> episodes) {
            this.at = at;
            this.episodes = episodes;
        }
    }

    /**
     * The series whose newest entry is a finished episode (still in the row) and whose episode list is missing or older than
     * {@link #EPISODES_FRESH_MS}. Only the rate limit of {@link #claimEpisodeRequest} is not applied here.
     */
    public List<String> seriesNeedingEpisodes(long now) {
        Map<String, List<Entry>> byTitle = new HashMap<>();

        for (Entry entry : allEntries()) {
            if (!entry.removed && entry.season > 0) {
                List<Entry> entries = byTitle.get(entry.titleId);

                if (entries == null) {
                    entries = new ArrayList<>();
                    byTitle.put(entry.titleId, entries);
                }

                entries.add(entry);
            }
        }

        List<String> due = new ArrayList<>();

        for (Map.Entry<String, List<Entry>> title : byTitle.entrySet()) {
            Entry anchor = anchorOf(title.getValue(), Collections.emptySet());

            if (anchor == null || !anchor.isWatched() || dismissedAt(title.getKey()) >= anchor.updatedAt) {
                continue;
            }

            long at = episodesStoredAt(title.getKey());

            if (at <= 0 || now - at >= EPISODES_FRESH_MS) {
                due.add(title.getKey());
            }
        }

        Collections.sort(due);

        return due;
    }

    /** Takes the right to request the series' episode list now: false while the last request is less than {@link #EPISODE_REQUEST_GAP_MS} old */
    public boolean claimEpisodeRequest(String titleId, long now) {
        synchronized (LOCK) {
            long last = mEpisodeRequests.getLong(titleId, 0);

            if (last > 0 && now - last < EPISODE_REQUEST_GAP_MS) {
                return false;
            }

            mEpisodeRequests.edit().putLong(titleId, now).apply();

            return true;
        }
    }

    /** Gives back the right taken by {@link #claimEpisodeRequest} when its request was interrupted before it said anything */
    public void releaseEpisodeRequest(String titleId) {
        synchronized (LOCK) {
            mEpisodeRequests.edit().remove(titleId).apply();
        }
    }

    /**
     * Takes a title out of the row; watching it again puts it back. Finished entries keep their marks and episode positions stay, so opening
     * an episode later resumes: only a title-level removal (id = the title's IMDb id) is stored and queued. A film marked watched is left alone.
     */
    public void removeFromContinue(String titleId, long now) {
        if (titleId == null || titleId.isEmpty()) {
            return;
        }

        Entry own = get(titleId);

        if (own == null || !own.isWatched()) {
            Entry shape = own;

            for (Entry entry : allEntries()) {
                if (shape == null && titleId.equals(entry.titleId)) {
                    shape = entry;
                }
            }

            write(new Entry(titleId, shape == null ? "" : shape.type, titleId, shape == null ? "" : shape.name, shape == null ? "" : shape.poster,
                    0, 0, 0, shape == null ? 0 : shape.durationMs, now, "", true, 0));
        }
    }

    /** A film counts as watched: it leaves Continue watching and shows its mark */
    public void markWatched(String titleId, String type, String name, String poster, long now) {
        save(titleId, type, titleId, name, poster, 0, 0, 1, 1, now);
    }

    /**
     * Stores a position and queues it for the server. A new position under {@link #MIN_RESUME_MS} that is not finished is not written
     * and not queued when the stored entry is not a removal and is finished or has {@link #MIN_RESUME_MS} or more, so a short start
     * never replaces a real position or a watched mark. Returns true when the entry was stored.
     */
    public boolean save(String id, String type, String titleId, String name, String poster, int season, int episode, long positionMs, long durationMs,
                        long now) {
        if (id == null || id.isEmpty() || durationMs <= 0 || positionMs < 0) {
            return false;
        }

        Entry stored = get(id);
        boolean finished = positionMs >= durationMs * WATCHED_SHARE;

        if (stored != null && !stored.removed && (stored.isWatched() || stored.positionMs >= MIN_RESUME_MS)
                && positionMs < MIN_RESUME_MS && !finished) {
            return false;
        }

        write(new Entry(id, type, titleId, name, poster, season, episode, positionMs, durationMs, now, "", false, 0), false);
        return true;
    }

    /** Stores an entry and queues its id for the server. Used by local changes only; {@link #merge} does not queue. */
    private void write(Entry entry) {
        write(entry, false);
    }

    /**
     * Stores and queues an entry; a migrated removal is flagged so the sync checks the server before it is sent. The base of the id is not
     * touched here: it is the server copy the TV last received or sent (see {@link #setBase}), so a local change never makes its own time
     * the base.
     */
    private void write(Entry entry, boolean migrated) {
        try {
            mPrefs.edit().putString(entry.id, toJson(entry).toString()).apply();
        } catch (JSONException e) {
            return;
        }

        synchronized (LOCK) {
            Set<String> pending = pendingIds();

            pending.add(entry.id);
            saveIds(pending);

            Set<String> flagged = migratedIds();

            if (migrated ? flagged.add(entry.id) : flagged.remove(entry.id)) {
                saveMigratedIds(flagged);
            }
        }
    }

    /** A change from the server: the newer change wins, an equal time keeps the larger position. Never queued. */
    public boolean merge(Entry remote) {
        if (remote == null || remote.id == null || remote.id.isEmpty()) {
            return false;
        }

        Entry local = get(remote.id);

        if (local != null && (remote.updatedAt < local.updatedAt
                || (remote.updatedAt == local.updatedAt && !remote.removed && remote.positionMs <= local.positionMs))) {
            return false;
        }

        if (remote.removed && local != null && local.isWatched()) {
            return false;
        }

        try {
            mPrefs.edit().putString(remote.id, toJson(remote).toString()).apply();
        } catch (JSONException e) {
            return false;
        }

        setBase(remote.id, remote.updatedAt);

        return true;
    }

    /** The changes made on this TV that the server has not taken yet, the newest state of each id */
    public List<Entry> pending() {
        List<Entry> entries = new ArrayList<>();

        synchronized (LOCK) {
            for (String id : pendingIds()) {
                Entry entry = get(id);

                if (entry != null) {
                    entries.add(entry);
                }
            }
        }

        return entries;
    }

    /** Drops ids the server took, unless the id changed after {@code upToUpdatedAt} (a newer change stays queued) */
    public void clearPending(Collection<String> ids, long upToUpdatedAt) {
        synchronized (LOCK) {
            Set<String> pending = pendingIds();
            Set<String> flagged = migratedIds();
            boolean changed = false;
            boolean flaggedChanged = false;

            for (String id : ids) {
                Entry entry = get(id);

                if (entry == null || entry.updatedAt <= upToUpdatedAt) {
                    changed |= pending.remove(id);
                    flaggedChanged |= flagged.remove(id);
                }
            }

            if (changed) {
                saveIds(pending);
            }

            if (flaggedChanged) {
                saveMigratedIds(flagged);
            }
        }
    }

    public long seq() {
        return mSync.getLong(KEY_SEQ, 0);
    }

    void setSeq(long seq) {
        mSync.edit().putLong(KEY_SEQ, Math.max(seq, seq())).apply();
    }

    private Set<String> pendingIds() {
        Set<String> ids = new LinkedHashSet<>();
        String text = mSync.getString(KEY_PENDING, null);

        if (text == null) {
            return ids;
        }

        try {
            JSONArray array = new JSONArray(text);

            for (int i = 0; i < array.length(); i++) {
                ids.add(array.getString(i));
            }
        } catch (JSONException e) {
            ids.clear();
        }

        return ids;
    }

    private void saveIds(Set<String> ids) {
        mSync.edit().putString(KEY_PENDING, new JSONArray(new ArrayList<>(ids)).toString()).apply();
    }

    private Set<String> migratedIds() {
        return readIds(KEY_MIGRATED);
    }

    private void saveMigratedIds(Set<String> ids) {
        writeIds(KEY_MIGRATED, ids);
    }

    private Set<String> readIds(String key) {
        Set<String> ids = new LinkedHashSet<>();
        String text = mSync.getString(key, null);

        if (text == null) {
            return ids;
        }

        try {
            JSONArray array = new JSONArray(text);

            for (int i = 0; i < array.length(); i++) {
                ids.add(array.getString(i));
            }
        } catch (JSONException e) {
            ids.clear();
        }

        return ids;
    }

    private void writeIds(String key, Set<String> ids) {
        mSync.edit().putString(key, new JSONArray(new ArrayList<>(ids)).toString()).apply();
    }

    static JSONObject toJson(Entry entry) throws JSONException {
        return new JSONObject()
                .put("type", entry.type).put("titleId", entry.titleId).put("name", entry.name).put("poster", entry.poster == null ? "" : entry.poster)
                .put("season", entry.season).put("episode", entry.episode).put("position", entry.positionMs).put("duration", entry.durationMs)
                .put("updated", entry.updatedAt).put("device", entry.device).put("removed", entry.removed);
    }

    @Nullable
    public Entry get(String id) {
        return parse(id, mPrefs.getString(id, null));
    }

    public boolean isWatched(String id) {
        Entry entry = get(id);

        return entry != null && entry.isWatched();
    }

    /**
     * The "Continue watching" row, newest first, from this TV's progress and watched marks alone. Each title has one anchor: its
     * newest started or finished entry (an entry under {@link #MIN_RESUME_MS} that is not finished never anchors). A started anchor
     * is a resume card. A film that is finished leaves. A finished episode keeps its series with the first aired episode after it
     * that is not finished ("Next: S01E02 ..."), or a finished card when no list is known; the series leaves when no unfinished
     * episode is left or none of them has aired. A title removed from the row stays out until progress newer than the removal is
     * stored. Every title considered logs one line (tag UtubotFilms).
     */
    public List<Row> continueRow(long now) {
        return continueRow(now, Collections.emptySet());
    }

    /**
     * The same row, with watched ids that are authoritative for this draw: a film's title id or an episode id ({@code tt..:S:E})
     * counts as finished as well as this TV's own watched marks. The server's Continue answer carries the watched set, so a fresh
     * copy draws its queued titles with it instead of this TV's local state store; the local fallback passes this TV's states.
     */
    public List<Row> continueRow(long now, Set<String> watchedIds) {
        Map<String, List<Entry>> byTitle = new LinkedHashMap<>();

        for (Entry entry : allEntries()) {
            List<Entry> entries = byTitle.get(entry.titleId);

            if (entries == null) {
                entries = new ArrayList<>();
                byTitle.put(entry.titleId, entries);
            }

            entries.add(entry);
        }

        List<Row> result = new ArrayList<>();

        for (Map.Entry<String, List<Entry>> title : byTitle.entrySet()) {
            Row row = rowOf(title.getKey(), title.getValue(), now, watchedIds == null ? Collections.emptySet() : watchedIds);

            if (row != null) {
                result.add(row);
            }
        }

        Collections.sort(result, (a, b) -> Long.compare(b.entry.updatedAt, a.entry.updatedAt));

        return result;
    }

    @Nullable
    private Row rowOf(String titleId, List<Entry> all, long now, Set<String> watchedIds) {
        List<Entry> live = new ArrayList<>();
        Entry dismissal = null;

        for (Entry entry : all) {
            if (!entry.removed) {
                live.add(entry);
            } else if (titleId.equals(entry.id)) {
                dismissal = entry;
            }
        }

        if (live.isEmpty()) {
            logLine(titleId, nameOf(all), "hidden reason=" + (dismissal != null ? "dismissed" : "below_floor") + " anchor=none episodes="
                    + episodesOf(titleId).size());

            return null;
        }

        Entry anchor = anchorOf(live, watchedIds);
        Set<String> finished = new HashSet<>();

        for (Entry entry : live) {
            if (entry.season > 0 && finishedEntry(entry, watchedIds)) {
                finished.add(episodeKey(entry.season, entry.episode));
            }
        }

        String name = nameOf(all);
        String anchorCode = anchor == null ? "none" : anchorCode(anchor);
        int episodeCount = episodesOf(titleId).size();

        if (dismissal != null && anchor != null && dismissal.updatedAt >= anchor.updatedAt) {
            logLine(titleId, name, "hidden reason=dismissed anchor=" + anchorCode + " episodes=" + episodeCount);

            return null;
        }

        if (anchor == null) {
            logLine(titleId, name, "hidden reason=below_floor anchor=none episodes=" + episodeCount);

            return null;
        }

        boolean series = anchor.season > 0;

        if (!finishedEntry(anchor, watchedIds)) {
            logLine(titleId, name, "shown kind=resume anchor=" + anchorCode + " episodes=" + episodeCount);

            return new Row(anchor, series ? anchor.season : 0, anchor.episode, episodeTitle(anchor, anchor.season, anchor.episode), RowKind.RESUME);
        }

        if (!series) {
            logLine(titleId, name, "hidden reason=film_finished anchor=" + anchorCode + " episodes=" + episodeCount);

            return null;
        }

        UtubotFilmsCatalog.Episode next = null;
        boolean laterUnaired = false;

        for (UtubotFilmsCatalog.Episode episode : episodesOf(titleId)) {
            boolean after = episode.season > anchor.season || (episode.season == anchor.season && episode.number > anchor.episode);

            if (!after || finished.contains(episodeKey(episode.season, episode.number))
                    || watchedIds.contains(titleId + ":" + episode.season + ":" + episode.number)) {
                continue;
            }

            if (episode.isAired(now)) {
                next = episode;
                break;
            }

            laterUnaired = true;
        }

        if (next != null) {
            logLine(titleId, name, "shown kind=next anchor=" + anchorCode + " episodes=" + episodeCount + " next="
                    + episodeCode(next.season, next.number));

            return new Row(anchor, next.season, next.number, next.shortTitle(), RowKind.NEXT);
        }

        if (episodeCount == 0) {
            logLine(titleId, name, "shown kind=finished_unknown anchor=" + anchorCode + " episodes=0 next=unknown");

            return new Row(anchor, anchor.season, anchor.episode, "", RowKind.FINISHED_UNKNOWN);
        }

        logLine(titleId, name, "hidden reason=" + (laterUnaired ? "waiting_for_air_date" : "series_complete") + " anchor=" + anchorCode
                + " episodes=" + episodeCount + " next=none");

        return null;
    }

    /**
     * The newest started or finished entry of a title; an entry under {@link #MIN_RESUME_MS} that is not finished is never the anchor.
     * A started episode earlier than the furthest finished or started one takes over only when it played {@link #MIN_REWATCH_MS} or
     * {@link #REWATCH_SHARE} of its length; its position stays for the episode itself. A watched id outside this TV's progress marks
     * its entry finished (the server's authoritative watched set when it is passed).
     */
    @Nullable
    private static Entry anchorOf(List<Entry> live, Set<String> watchedIds) {
        List<Entry> anchors = new ArrayList<>();
        Entry furthest = null;

        for (Entry entry : live) {
            if (finishedEntry(entry, watchedIds) || entry.positionMs >= MIN_RESUME_MS) {
                anchors.add(entry);

                if (isSeriesEpisode(entry) && (furthest == null || episodeAfter(entry, furthest))) {
                    furthest = entry;
                }
            }
        }

        Entry anchor = null;

        for (Entry entry : anchors) {
            if (isSeriesEpisode(entry) && !entry.isWatched() && furthest != null && episodeBefore(entry, furthest)) {
                boolean enough = entry.positionMs >= MIN_REWATCH_MS || entry.positionMs >= entry.durationMs * REWATCH_SHARE;

                if (!enough) {
                    continue;
                }
            }

            if (anchor == null || entry.updatedAt > anchor.updatedAt) {
                anchor = entry;
            }
        }

        return anchor;
    }

    /** A finished row: this TV's own position or mark, or a watched id the draw treats as authoritative */
    private static boolean finishedEntry(Entry entry, Set<String> watchedIds) {
        return entry.isWatched() || (entry.durationMs >= 120_000 && watchedIds.contains(entry.id));
    }

    private static boolean isSeriesEpisode(Entry entry) {
        return "series".equals(entry.type) && entry.season >= 0;
    }

    private static boolean episodeAfter(Entry a, Entry b) {
        return a.season > b.season || (a.season == b.season && a.episode > b.episode);
    }

    private static boolean episodeBefore(Entry a, Entry b) {
        return a.season < b.season || (a.season == b.season && a.episode < b.episode);
    }

    private static String nameOf(List<Entry> entries) {
        for (Entry entry : entries) {
            if (!entry.name.isEmpty()) {
                return entry.name;
            }
        }

        return "";
    }

    private static String episodeKey(int season, int number) {
        return season + ":" + number;
    }

    private static String episodeCode(int season, int number) {
        return String.format(java.util.Locale.US, "S%02dE%02d", season, number);
    }

    private static String anchorCode(Entry anchor) {
        return anchor.season > 0 ? episodeCode(anchor.season, anchor.episode) : "film";
    }

    /** One line per title considered by the row: {@code continue: <title> "<name>" shown|hidden ... source=local} */
    private static void logLine(String titleId, String name, String detail) {
        Log.i(UtubotFilmLog.TAG, "continue: " + titleId + " \"" + name + "\" " + detail + " source=local");
    }

    /** When the title was taken out of the row, -1 when it was not; the title's own entry carries the removal for a film */
    private long dismissedAt(String titleId) {
        Entry dismissal = get(titleId);

        return dismissal != null && dismissal.removed ? dismissal.updatedAt : -1;
    }

    /** Whether the title was taken out of the row at or after {@code updatedAt}: a row dated before that stays hidden */
    public boolean dismissedAfter(String titleId, long updatedAt) {
        return dismissedAt(titleId) >= updatedAt;
    }

    private List<Entry> allEntries() {
        List<Entry> entries = new ArrayList<>();

        for (Map.Entry<String, ?> stored : mPrefs.getAll().entrySet()) {
            Entry entry = stored.getValue() instanceof String ? parse(stored.getKey(), (String) stored.getValue()) : null;

            if (entry != null) {
                entries.add(entry);
            }
        }

        return entries;
    }

    private String episodeTitle(Entry entry, int season, int number) {
        for (UtubotFilmsCatalog.Episode episode : episodesOf(entry.titleId)) {
            if (episode.season == season && episode.number == number) {
                return episode.shortTitle();
            }
        }

        return "";
    }

    /** Where the position was left on another TV: "Resumed from Den at 12:34"; empty when this TV stopped it or the device is unknown */
    public static String resumedFrom(@Nullable Entry entry, String thisDevice) {
        if (entry == null || entry.device.isEmpty() || entry.device.equals(thisDevice) || entry.resumeMs() <= 0) {
            return "";
        }

        return "Resumed from " + entry.device + " at " + clock(entry.resumeMs());
    }

    /** "12:34" or "1:02:03" */
    public static String clock(long millis) {
        long seconds = millis / 1000;
        long hours = seconds / 3600;
        long minutes = seconds % 3600 / 60;

        return hours > 0 ? String.format(java.util.Locale.US, "%d:%02d:%02d", hours, minutes, seconds % 60)
                : String.format(java.util.Locale.US, "%d:%02d", minutes, seconds % 60);
    }

    /** "40 min left" (rounded up to a whole minute), "1 h 5 min left"; empty for no time left */
    public static String timeLeft(long leftMs) {
        if (leftMs <= 0) {
            return "";
        }

        long minutes = (leftMs + MINUTE_MS - 1) / MINUTE_MS;

        if (minutes < HOUR_MINUTES) {
            return minutes + " min left";
        }

        long rest = minutes % HOUR_MINUTES;

        return minutes / HOUR_MINUTES + " h" + (rest > 0 ? " " + rest + " min" : "") + " left";
    }

    @Nullable
    static Entry parse(String id, @Nullable String text) {
        if (text == null) {
            return null;
        }

        try {
            JSONObject json = new JSONObject(text);

            return new Entry(id, json.optString("type"), json.optString("titleId", id), json.optString("name"), json.optString("poster"),
                    json.optInt("season"), json.optInt("episode"), json.optLong("position"), json.optLong("duration"), json.optLong("updated"),
                    json.optString("device"), json.optBoolean("removed", false), 0);
        } catch (JSONException e) {
            return null;
        }
    }
}
