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
import java.util.List;
import java.util.Objects;

/**
 * The server's "Continue watching" list (`GET /v1/films/continue`, ai/CONTRACT.md "Continue watching on the server"),
 * brought to this TV after each watch progress round and kept as its copy. The Films rows still draw from the local
 * rule ({@link UtubotFilmsProgress#continueRow}) until the next slice; this only fetches and stores. One refresh asks
 * with the stored ETag: a 304 only moves the time, a failure keeps the copy.
 */
public final class UtubotFilmsContinue {
    private static final String PREFS = "utubot_films_continue";
    private static final String KEY_BODY = "body";
    private static final String KEY_ETAG = "etag";
    private static final String KEY_FETCHED_AT = "fetched_at";
    private static final String PATH = "/films/continue";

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

    /** The parsed answer: the cards, the progress seq it was computed from, and how many titles it hides (kept only as a count) */
    public static final class Parsed {
        public final List<Card> items;
        public final long seq;
        public final int hiddenCount;

        public Parsed(List<Card> items, long seq, int hiddenCount) {
            this.items = items;
            this.seq = seq;
            this.hiddenCount = hiddenCount;
        }
    }

    private static final Parsed EMPTY = new Parsed(Collections.emptyList(), 0, 0);

    private final SharedPreferences mPrefs;

    public UtubotFilmsContinue(Context context) {
        mPrefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    /** The stored copy; empty when there is none or it cannot be read */
    public Parsed stored() {
        String body = mPrefs.getString(KEY_BODY, null);

        if (body == null) {
            return EMPTY;
        }

        try {
            return parse(body);
        } catch (JSONException e) {
            return EMPTY;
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

            return false;
        }

        Parsed parsed;

        try {
            parsed = parse(cache.body);
        } catch (JSONException e) {
            throw new IOException("The continue answer is not readable");
        }

        boolean changed = !parsed.items.equals(stored().items);
        SharedPreferences.Editor editor = mPrefs.edit()
                .putString(KEY_BODY, cache.body)
                .putLong(KEY_FETCHED_AT, System.currentTimeMillis());

        if (cache.etag != null) {
            editor.putString(KEY_ETAG, cache.etag);
        }

        editor.apply();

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

    /** The answer of `GET /v1/films/continue`; unknown keys are ignored and {@code hidden} is kept only as a count */
    public static Parsed parse(String body) throws JSONException {
        JSONObject root = new JSONObject(body);
        JSONArray items = root.optJSONArray("items");
        List<Card> cards = new ArrayList<>();

        for (int i = 0; items != null && i < items.length(); i++) {
            JSONObject o = items.getJSONObject(i);
            cards.add(new Card(o.optString("title_id", ""), o.optString("type", ""), o.optString("name", ""),
                    o.optString("poster", ""), o.optString("kind", ""), o.optString("id", ""), o.optInt("season", 0),
                    o.optInt("episode", 0), o.optString("episode_title", ""), o.optLong("position_ms", 0),
                    o.optLong("duration_ms", 0), o.optLong("updated_ms", 0), o.optString("device", ""),
                    o.isNull("reason") ? null : o.optString("reason", "")));
        }

        JSONArray hidden = root.optJSONArray("hidden");

        return new Parsed(cards, root.optLong("seq", 0), hidden == null ? 0 : hidden.length());
    }
}