package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;
import android.content.SharedPreferences;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * The owner's Stremio library as imported on this TV: the titles (the "My list" row), the resume
 * positions (feeding "Continue watching"), and the watched marks. The Stremio auth key never
 * reaches here; the backend imports on the owner's behalf and returns only the mapped titles. One
 * JSON blob, replaced whole on each import.
 */
public class UtubotFilmsWatchlist {
    private static final String PREFS = "utubot_films_watchlist";

    private final SharedPreferences mPrefs;

    public UtubotFilmsWatchlist(Context context) {
        mPrefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    /** Replace the imported library with the mapped items; the Continue watching list stays as it was */
    public void apply(List<UtubotStremioClient.ImportedItem> items) {
        mPrefs.edit().putString("items", toJson(items)).apply();
    }

    /** Replace the library and, when the server sent one, Stremio's Continue watching list */
    public void apply(UtubotStremioClient.ImportResult result) {
        SharedPreferences.Editor editor = mPrefs.edit().putString("items", toJson(result.items));

        if (result.continueItems != null) {
            editor.putString("continue", toJson(result.continueItems));
        }

        editor.putLong("synced_at", System.currentTimeMillis()).apply();
    }

    /** When this TV last took the library from the server (epoch ms), 0 when never */
    public long syncedAtMs() {
        return mPrefs.getLong("synced_at", 0);
    }

    private static String toJson(List<UtubotStremioClient.ImportedItem> items) {
        JSONArray json = new JSONArray();

        for (UtubotStremioClient.ImportedItem item : items) {
            try {
                json.put(new JSONObject()
                        .put("id", item.id)
                        .put("type", item.type)
                        .put("titleId", item.titleId)
                        .put("name", item.name)
                        .put("poster", item.poster == null ? "" : item.poster)
                        .put("season", item.season)
                        .put("episode", item.episode)
                        .put("position", item.positionMs)
                        .put("watched", item.watched)
                        .put("lastWatched", item.lastWatched)
                        .put("duration", item.durationMs)
                        .put("mtime", item.mtimeMs));
            } catch (JSONException e) {
                // an item with unusable text is not remembered
            }
        }

        return json.toString();
    }

    /** All imported items, in the order the backend returned them */
    public List<UtubotStremioClient.ImportedItem> all() {
        return read("items");
    }

    private List<UtubotStremioClient.ImportedItem> read(String key) {
        List<UtubotStremioClient.ImportedItem> items = new ArrayList<>();
        String text = mPrefs.getString(key, null);

        if (text == null) {
            return items;
        }

        try {
            JSONArray array = new JSONArray(text);

            for (int i = 0; i < array.length(); i++) {
                JSONObject item = array.getJSONObject(i);
                items.add(new UtubotStremioClient.ImportedItem(item.optString("id", ""),
                        item.optString("type", UtubotStremioClient.TYPE_MOVIE),
                        item.optString("titleId", item.optString("id", "")), item.optString("name", ""),
                        item.optString("poster", ""), item.optInt("season", 0), item.optInt("episode", 0),
                        item.optLong("position", 0), item.optBoolean("watched", false),
                        item.optLong("lastWatched", 0), item.optLong("duration", 0), item.optLong("mtime", 0)));
            }
        } catch (JSONException e) {
            // an unreadable store is treated as empty
        }

        return items;
    }

    /** The distinct titles for the "My list" row: one per title id, the title-level item when there is one */
    public List<UtubotStremioClient.ImportedItem> titles() {
        Map<String, UtubotStremioClient.ImportedItem> byTitle = new LinkedHashMap<>();

        for (UtubotStremioClient.ImportedItem item : all()) {
            UtubotStremioClient.ImportedItem current = byTitle.get(item.titleId);

            if (current == null || (item.isTitleLevel() && !current.isTitleLevel())) {
                byTitle.put(item.titleId, item);
            }
        }

        return new ArrayList<>(byTitle.values());
    }

    /**
     * The "Continue watching" row from the library: Stremio's own list when the server sent one (it has the
     * partly watched films and the series whose next episode is queued, newest first), else the older rule
     * of the resume positions in the imported items.
     */
    public List<UtubotStremioClient.ImportedItem> resume() {
        if (mPrefs.contains("continue")) {
            return read("continue");
        }

        return legacyResume();
    }

    private List<UtubotStremioClient.ImportedItem> legacyResume() {
        List<UtubotStremioClient.ImportedItem> byTitle = new ArrayList<>();
        Map<String, UtubotStremioClient.ImportedItem> seen = new LinkedHashMap<>();

        for (UtubotStremioClient.ImportedItem item : all()) {
            if (!item.watched && item.positionMs >= UtubotFilmsProgress.MIN_RESUME_MS && !seen.containsKey(item.titleId)) {
                seen.put(item.titleId, item);
                byTitle.add(item);
            }
        }

        Collections.sort(byTitle, (a, b) -> Long.compare(b.lastWatched, a.lastWatched));

        return byTitle;
    }

    /** Whether one id is a watched mark */
    public boolean isWatched(String id) {
        for (UtubotStremioClient.ImportedItem item : all()) {
            if (item.watched && item.id.equals(id)) {
                return true;
            }
        }

        return false;
    }

    /** The number of imported items, 0 when nothing has been imported yet */
    public int size() {
        return all().size();
    }
}
