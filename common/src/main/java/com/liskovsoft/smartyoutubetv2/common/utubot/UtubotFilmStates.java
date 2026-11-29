package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;
import android.content.SharedPreferences;

import androidx.annotation.Nullable;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * This TV's copy of the films library states (Want to watch, Watched, Liked, Disliked). The u·tubot server is the source of truth
 * ({@code /v1/films/states}); this copy makes a toggle show at once and is brought up to date by {@link UtubotFilmStatesSync}. A change is
 * applied here first (optimistic) and kept in a queue until the server has taken it; the server's change feed then settles any conflict.
 * Liked and Disliked exclude each other (the server applies the same rule). Watched is per film, or per episode for a series.
 */
public final class UtubotFilmStates {
    public static final String WANT_TO_WATCH = "want_to_watch";
    public static final String WATCHED = "watched";
    public static final String LIKED = "liked";
    public static final String DISLIKED = "disliked";

    private static final String PREFS = "utubot_film_states";
    private static final String KEY_STATES = "states";
    private static final String KEY_PENDING = "pending";
    private static final String KEY_SEQ = "seq";

    /** One state of a title (or of one episode): on or off, when it changed, and the title's name for the lists */
    public static final class Entry {
        public final String titleId;
        /** Empty for a title-level state; the episode id ({@code tt..:S:E}) for the watched mark of an episode */
        public final String videoId;
        public final String state;
        public final boolean on;
        public final long atMs;
        public final String type;
        public final String name;
        public final String poster;

        public Entry(String titleId, String videoId, String state, boolean on, long atMs, String type, String name, String poster) {
            this.titleId = titleId;
            this.videoId = videoId == null ? "" : videoId;
            this.state = state;
            this.on = on;
            this.atMs = atMs;
            this.type = type == null || type.isEmpty() ? UtubotStremioClient.TYPE_MOVIE : type;
            this.name = name == null ? "" : name;
            this.poster = poster == null ? "" : poster;
        }

        String key() {
            return titleId + "|" + videoId + "|" + state;
        }
    }

    /** A title in one of the lists */
    public static final class Title {
        public final String id;
        public final String type;
        public final String name;
        public final String poster;
        public final long atMs;

        Title(Entry entry) {
            this.id = entry.titleId;
            this.type = entry.type;
            this.name = entry.name;
            this.poster = entry.poster;
            this.atMs = entry.atMs;
        }
    }

    /** The copy is read and written from the UI and from the sync threads, always whole */
    private static final Object LOCK = new Object();

    private final SharedPreferences mPrefs;

    public UtubotFilmStates(Context context) {
        mPrefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    public boolean isOn(String titleId, String videoId, String state) {
        Entry entry = load(KEY_STATES).get(new Entry(titleId, videoId, state, false, 0, "", "", "").key());

        return entry != null && entry.on;
    }

    public boolean isOn(String titleId, String state) {
        return isOn(titleId, "", state);
    }

    /** Whether the title is hidden from catalog and search rows: disliked */
    public boolean isDisliked(String titleId) {
        return isOn(titleId, DISLIKED);
    }

    /**
     * Turns a state on or off on this TV now and queues the change for the server. Turning Liked on turns Disliked off, and the other way
     * round. {@link UtubotFilmStatesSync#flushAsync} sends the queue.
     */
    public void set(String titleId, String videoId, String state, boolean on, String type, String name, String poster, long nowMs) {
        synchronized (LOCK) {
            Entry entry = new Entry(titleId, videoId, state, on, nowMs, type, name, poster);
            Map<String, Entry> states = load(KEY_STATES);
            Map<String, Entry> pending = load(KEY_PENDING);
            apply(states, entry);
            pending.remove(entry.key());
            pending.put(entry.key(), entry);
            save(KEY_STATES, states);
            save(KEY_PENDING, pending);
        }
    }

    /** Titles with a title-level state on, newest change first. Watched also lists a series with one watched episode. */
    public List<Title> titles(String state) {
        Map<String, Entry> byTitle = new LinkedHashMap<>();

        for (Entry entry : load(KEY_STATES).values()) {
            boolean match = entry.on && entry.state.equals(state) && (entry.videoId.isEmpty() || WATCHED.equals(state));

            if (!match) {
                continue;
            }

            Entry current = byTitle.get(entry.titleId);

            if (current == null || entry.atMs > current.atMs) {
                byTitle.put(entry.titleId, entry);
            }
        }

        List<Title> titles = new ArrayList<>();

        for (Entry entry : byTitle.values()) {
            titles.add(new Title(entry));
        }

        Collections.sort(titles, (a, b) -> Long.compare(b.atMs, a.atMs));

        return titles;
    }

    /** The changes the server has not taken yet, oldest first */
    public List<Entry> pending() {
        return new ArrayList<>(load(KEY_PENDING).values());
    }

    /** Drops a queued change once the server took it, unless a newer change to the same state was queued meanwhile */
    public void settle(Entry sent) {
        synchronized (LOCK) {
            Map<String, Entry> pending = load(KEY_PENDING);
            Entry queued = pending.get(sent.key());
    
            if (queued != null && queued.atMs <= sent.atMs) {
                pending.remove(sent.key());
                save(KEY_PENDING, pending);
            }
        }
    }

    public long seq() {
        return mPrefs.getLong(KEY_SEQ, 0);
    }

    /** Takes the server's changes (its word wins), except for a state this TV has a newer change waiting for */
    public void applyFeed(List<Entry> changes, long seq) {
        synchronized (LOCK) {
            Map<String, Entry> states = load(KEY_STATES);
            Map<String, Entry> pending = load(KEY_PENDING);
    
            for (Entry change : changes) {
                Entry queued = pending.get(change.key());
    
                if (queued != null) {
                    continue;
                }
    
                if (change.on) {
                    apply(states, change);
                } else {
                    states.remove(change.key());
                }
            }
    
            save(KEY_STATES, states);
            mPrefs.edit().putLong(KEY_SEQ, Math.max(seq, seq())).apply();
        }
    }

    private static void apply(Map<String, Entry> states, Entry entry) {
        String other = LIKED.equals(entry.state) ? DISLIKED : DISLIKED.equals(entry.state) ? LIKED : null;

        if (entry.on && other != null) {
            states.remove(new Entry(entry.titleId, "", other, false, 0, "", "", "").key());
        }

        if (entry.on) {
            states.put(entry.key(), entry);
        } else {
            states.remove(entry.key());
        }
    }

    private Map<String, Entry> load(String key) {
        Map<String, Entry> map = new LinkedHashMap<>();
        String text = mPrefs.getString(key, null);

        if (text == null) {
            return map;
        }

        try {
            JSONArray array = new JSONArray(text);

            for (int i = 0; i < array.length(); i++) {
                JSONObject o = array.getJSONObject(i);
                Entry entry = new Entry(o.getString("t"), o.optString("v", ""), o.getString("s"), o.optBoolean("on", true), o.optLong("at", 0),
                        o.optString("type", ""), o.optString("name", ""), o.optString("poster", ""));
                map.put(entry.key(), entry);
            }
        } catch (JSONException e) {
            // an unreadable copy is treated as empty; the next sync brings it back from the server
        }

        return map;
    }

    private void save(String key, Map<String, Entry> map) {
        JSONArray array = new JSONArray();

        for (Entry entry : map.values()) {
            try {
                array.put(new JSONObject().put("t", entry.titleId).put("v", entry.videoId).put("s", entry.state).put("on", entry.on)
                        .put("at", entry.atMs).put("type", entry.type).put("name", entry.name).put("poster", entry.poster));
            } catch (JSONException e) {
                // an entry with unusable text is not kept
            }
        }

        mPrefs.edit().putString(key, array.toString()).apply();
    }

    /** The "Show disliked titles" setting is read here so rows and search filter in one place */
    public static boolean hides(Context context, @Nullable String titleId) {
        if (titleId == null || UtubotSettings.instance(context).isFilmsShowDisliked()) {
            return false;
        }

        return new UtubotFilmStates(context).isDisliked(titleId);
    }
}
