package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;
import android.content.SharedPreferences;

import androidx.annotation.Nullable;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.IOException;
import java.util.ArrayList;
import java.util.Collection;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;

/**
 * The scores of a film or series — IMDb out of ten, Rotten Tomatoes in percent — as the server states them
 * (`GET /v1/films/ratings`, `ai/CONTRACT.md`). The TV only reads: it names no ratings service and holds no key
 * of one. What the server answered is kept on this TV (`utubot_films_ratings`), so a poster shows its score at
 * once and a screen with no server still shows what it learned before; a title is asked again after a day.
 */
public final class UtubotFilmRatings {
    private static final String PREFS = "utubot_films_ratings";
    private static final String SCORES = "scores";
    /** How long a title the server was asked about is kept before it is asked again */
    public static final long STALE_MS = 24 * 3600 * 1000L;
    private static final double MAX_IMDB = 10.0;
    private static final int MAX_PERCENT = 100;
    /** One read-modify-write of the store at a time: Browse, Search and the details screen refresh from their own threads */
    private static final Object STORE_LOCK = new Object();

    /** Where the scores come from: the backend client in the app, a fake in tests */
    public interface Source {
        /** The scores of `ids`, keyed by IMDb id; one empty score per id when the server holds no key of its own */
        Map<String, Score> ratings(List<String> ids) throws IOException;
    }

    /** One title's scores; 0 means the server names none */
    public static final class Score {
        public final double imdb;
        public final int critics;
        public final int audience;
        /** When this TV last asked about the title (epoch ms) */
        public final long at;

        public Score(double imdb, int critics, int audience, long at) {
            this.imdb = imdb;
            this.critics = critics;
            this.audience = audience;
            this.at = at;
        }

        public boolean isEmpty() {
            return imdb <= 0 && critics <= 0 && audience <= 0;
        }

        public String imdbText() {
            return imdb > 0 ? String.format(Locale.US, "IMDb %.1f", imdb) : "";
        }

        public String criticsText() {
            return critics > 0 ? "RT " + critics + "%" : "";
        }

        public String audienceText() {
            return audience > 0 ? "audience " + audience + "%" : "";
        }

        /** The Rotten Tomatoes score as it fits on a poster: the percent, its name left to the details screen */
        public String badgeText() {
            return critics > 0 ? critics + "%" : "";
        }

        /**
         * The badge on a poster: the IMDb score and the Rotten Tomatoes one, whichever the server named, and short
         * enough for the width of a poster (a poster is half a video card, and its badge ends in an ellipsis when
         * it does not fit: "IMDb 8.9 · RT 91%" lost its percent, so the badge carries the percent and no name for
         * it). The details screen names both in full.
         */
        public String badge() {
            return join(" · ", imdbText(), badgeText());
        }
    }

    private UtubotFilmRatings() {
    }

    /** One item of the server's answer; a score it does not name stays 0 */
    public static Score parse(@Nullable JSONObject item, long at) {
        if (item == null) {
            return new Score(0, 0, 0, at);
        }

        return new Score(clamp(item.optDouble("imdb", 0), MAX_IMDB), clamp(item.optInt("rt_critics", 0), MAX_PERCENT),
                clamp(item.optInt("rt_audience", 0), MAX_PERCENT), at);
    }

    /** What this TV knows about the scores of the titles it showed before */
    public static Map<String, Score> load(Context context) {
        Map<String, Score> result = new LinkedHashMap<>();
        String text = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getString(SCORES, "");

        try {
            JSONArray stored = new JSONArray(text);

            for (int i = 0; i < stored.length(); i++) {
                JSONObject entry = stored.optJSONObject(i);
                String id = entry == null ? "" : entry.optString("id", "");

                if (!id.isEmpty()) {
                    result.put(id, new Score(entry.optDouble("imdb", 0), entry.optInt("critics", 0),
                            entry.optInt("audience", 0), entry.optLong("at", 0)));
                }
            }
        } catch (JSONException e) {
            // An unreadable store is an empty one: the titles are asked again
        }

        return result;
    }

    public static void save(Context context, Map<String, Score> scores) {
        write(context, scores, Long.MIN_VALUE);
    }

    /**
     * Writes the store, dropping the titles asked about before {@code keepFromMs} (the store does not grow forever;
     * a dropped title is asked again when a screen shows it).
     */
    private static void write(Context context, Map<String, Score> scores, long keepFromMs) {
        JSONArray stored = new JSONArray();

        for (Map.Entry<String, Score> entry : scores.entrySet()) {
            Score score = entry.getValue();

            if (score.at < keepFromMs) {
                continue;
            }

            try {
                stored.put(new JSONObject().put("id", entry.getKey()).put("imdb", score.imdb)
                        .put("critics", score.critics).put("audience", score.audience).put("at", score.at));
            } catch (JSONException e) {
                // A score that cannot be stored is left out; the title is asked again
            }
        }

        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putString(SCORES, stored.toString()).apply();
    }

    /**
     * Asks the server for the titles whose score this TV does not have (or has not for a day), keeps what came
     * back and answers what it now knows. Blocking: call it off the main thread. A server that cannot be reached
     * or holds no key leaves what was known as it is. Two screens refreshing at once take the store one after
     * the other, so neither drops the other's scores; the ask itself goes out with the store free, so a screen
     * waiting on its server never holds up the store of another.
     */
    public static Map<String, Score> refresh(Context context, Source source, Collection<String> ids) throws IOException {
        Map<String, Score> kept = load(context);
        List<String> missing = missingOf(kept, ids);

        if (missing.isEmpty()) {
            return kept;
        }

        Map<String, Score> fresh = source.ratings(missing);

        synchronized (STORE_LOCK) {
            // Read again: another screen may have written while this one waited on the server
            Map<String, Score> store = load(context);

            if (fresh == null || fresh.isEmpty()) {
                return store;
            }

            store.putAll(fresh);
            write(context, store, System.currentTimeMillis() - STALE_MS);

            return store;
        }
    }

    /** The ids this TV has no score of, or has not for a day (the titles worth asking the server about) */
    private static List<String> missingOf(Map<String, Score> kept, Collection<String> ids) {
        long now = System.currentTimeMillis();
        List<String> missing = new ArrayList<>();

        for (String id : new LinkedHashSet<>(ids)) {
            if (id == null || id.isEmpty()) {
                continue;
            }

            Score score = kept.get(id);

            if (score == null || now - score.at >= STALE_MS) {
                missing.add(id);
            }
        }

        return missing;
    }

    /** Whether two readings of the store show the same scores (the day a title was asked about is not a score) */
    public static boolean same(@Nullable Map<String, Score> before, @Nullable Map<String, Score> after) {
        Map<String, Score> first = before == null ? Collections.emptyMap() : before;
        Map<String, Score> second = after == null ? Collections.emptyMap() : after;
        java.util.Set<String> ids = new LinkedHashSet<>(first.keySet());
        ids.addAll(second.keySet());

        for (String id : ids) {
            if (!sameScore(first.get(id), second.get(id))) {
                return false;
            }
        }

        return true;
    }

    private static boolean sameScore(@Nullable Score one, @Nullable Score other) {
        double imdb = one == null ? 0 : one.imdb;
        int critics = one == null ? 0 : one.critics;
        int audience = one == null ? 0 : one.audience;

        return imdb == (other == null ? 0 : other.imdb) && critics == (other == null ? 0 : other.critics)
                && audience == (other == null ? 0 : other.audience);
    }

    /** The ids of the poster cards, in the order they are shown (the titles a screen asks the scores of) */
    public static List<String> idsOf(@Nullable List<Video> cards) {
        List<String> ids = new ArrayList<>();

        for (Video card : cards == null ? Collections.<Video>emptyList() : cards) {
            if (card != null && card.filmCard != null && !card.filmCard.id.isEmpty() && !ids.contains(card.filmCard.id)) {
                ids.add(card.filmCard.id);
            }
        }

        return ids;
    }

    private static int clamp(int value, int max) {
        return value > 0 && value <= max ? value : 0;
    }

    private static double clamp(double value, double max) {
        return value > 0 && value <= max ? value : 0;
    }

    private static String join(String separator, String... parts) {
        StringBuilder text = new StringBuilder();

        for (String part : parts) {
            if (part != null && !part.isEmpty()) {
                text.append(text.length() > 0 ? separator : "").append(part);
            }
        }

        return text.toString();
    }
}