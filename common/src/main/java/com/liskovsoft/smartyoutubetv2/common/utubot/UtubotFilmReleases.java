package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;
import android.content.SharedPreferences;

import androidx.annotation.Nullable;

import org.json.JSONException;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.Iterator;
import java.util.List;

/**
 * What this TV knows about the film releases it asked cuts for, by the backend's id of the release: enough to open the release again in the
 * film player (the title, the episode, and the stream file's name and size that tell the stream apart). A cut is stored per release and
 * the backend and the ready-cut notice only know its id, which is not a YouTube video: opening it as one fails. The stream address is not
 * kept (it can carry a key and expires): the stream is looked up again by its release key.
 */
public final class UtubotFilmReleases {
    private static final String PREFS = "utubot_film_releases";
    private static final int MAX_ENTRIES = 200;
    private static final String KEY_VIDEO_ID = "videoId";

    /** One release: the title it belongs to and the stream file that makes it */
    public static final class Facts {
        public final String videoId;
        public final String progressId;
        public final String type;
        public final String titleId;
        public final String name;
        @Nullable
        public final String poster;
        public final int season;
        public final int episode;
        public final String streamName;
        public final long sizeBytes;
        public final String year;
        public final String episodeTitle;
        public final long savedAtMs;

        Facts(String videoId, String progressId, String type, String titleId, String name, @Nullable String poster, int season, int episode,
              String streamName, long sizeBytes, String year, String episodeTitle, long savedAtMs) {
            this.videoId = videoId;
            this.progressId = progressId;
            this.type = type;
            this.titleId = titleId;
            this.name = name;
            this.poster = poster;
            this.season = season;
            this.episode = episode;
            this.streamName = streamName;
            this.sizeBytes = sizeBytes;
            this.year = year;
            this.episodeTitle = episodeTitle;
            this.savedAtMs = savedAtMs;
        }

        /** The release key of the stream these facts name; the backend's {@code release_key} */
        public String releaseKey() {
            return UtubotFilmPlay.normalizeReleaseKey(sizeBytes > 0 ? streamName + "|" + sizeBytes : streamName);
        }

        /** The film to play for one of the title's streams that has this release's key; the position is the title's */
        public UtubotFilmPlay filmFor(UtubotRealDebridClient.Stream stream, long startMs) {
            UtubotFilmPlay film = new UtubotFilmPlay(progressId, type, titleId, name, poster, season, episode, stream.url, stream.name, startMs,
                    stream.sizeBytes);
            film.setCatalogue(year, episodeTitle);

            return film;
        }
    }

    private final SharedPreferences mPrefs;

    public UtubotFilmReleases(Context context) {
        mPrefs = context.getApplicationContext().getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    /** Remembers the release of a film that a cut is asked for or followed */
    public synchronized void remember(@Nullable UtubotFilmPlay film, long nowMs) {
        if (film == null || film.streamName.isEmpty()) {
            return;
        }

        try {
            JSONObject all = load();
            JSONObject one = new JSONObject();
            one.put("progressId", film.progressId);
            one.put("type", film.type);
            one.put("titleId", film.titleId);
            one.put("name", film.name);
            one.put("poster", film.poster == null ? "" : film.poster);
            one.put("season", film.season);
            one.put("episode", film.episode);
            one.put("streamName", film.streamName);
            one.put("sizeBytes", film.sizeBytes);
            one.put("year", film.year());
            one.put("episodeTitle", film.episodeTitle());
            one.put("savedAtMs", nowMs);
            all.put(film.videoId(), one);
            trim(all);
            mPrefs.edit().putString(KEY_VIDEO_ID, all.toString()).apply();
        } catch (JSONException e) {
            // a release that cannot be kept is opened from the film's own page
        }
    }

    @Nullable
    public synchronized Facts find(@Nullable String videoId) {
        if (videoId == null) {
            return null;
        }

        JSONObject one = load().optJSONObject(videoId);

        if (one == null) {
            return null;
        }

        String poster = one.optString("poster", "");

        return new Facts(videoId, one.optString("progressId"), one.optString("type"), one.optString("titleId"), one.optString("name"),
                poster.isEmpty() ? null : poster, one.optInt("season"), one.optInt("episode"), one.optString("streamName"),
                one.optLong("sizeBytes"), one.optString("year"), one.optString("episodeTitle"), one.optLong("savedAtMs"));
    }

    private JSONObject load() {
        try {
            return new JSONObject(mPrefs.getString(KEY_VIDEO_ID, "{}"));
        } catch (JSONException e) {
            return new JSONObject();
        }
    }

    private static void trim(JSONObject all) {
        while (all.length() > MAX_ENTRIES) {
            String oldest = null;
            long oldestAt = Long.MAX_VALUE;
            List<String> keys = new ArrayList<>();

            for (Iterator<String> it = all.keys(); it.hasNext(); ) {
                keys.add(it.next());
            }

            for (String key : keys) {
                long at = all.optJSONObject(key) == null ? 0 : all.optJSONObject(key).optLong("savedAtMs");

                if (at < oldestAt) {
                    oldestAt = at;
                    oldest = key;
                }
            }

            if (oldest == null) {
                return;
            }

            all.remove(oldest);
        }
    }
}
