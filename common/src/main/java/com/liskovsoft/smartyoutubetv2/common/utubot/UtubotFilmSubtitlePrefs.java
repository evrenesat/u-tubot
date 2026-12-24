package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;
import android.content.SharedPreferences;

import androidx.annotation.Nullable;

import org.json.JSONException;
import org.json.JSONObject;

import java.util.HashMap;
import java.util.Iterator;
import java.util.Map;

/**
 * The remembered subtitle choice of the films: whether subtitles come on, the language, and the last track the viewer chose (its
 * language and source). One account default and one entry per series or film. The default is the only on or off — the last one the
 * viewer chose anywhere wins everywhere — and a title's entry only picks the language and the track while it is on. Kept on this TV
 * and sent to the server ({@code /v1/films/prefs/subtitles}); the newest copy wins, the server keeps the document as sent.
 */
public final class UtubotFilmSubtitlePrefs {
    private static final String PREFS = "utubot_film_subtitle_prefs";
    private static final String KEY_DOCUMENT = "document";
    public static final String DEFAULT_LANGUAGE = "en";
    /** What applies when the viewer never chose: on, in no language of their own (the settings' subtitle language then) */
    private static final Entry UNCHOSEN = new Entry(true, "", null);

    private final SharedPreferences mPrefs;

    public UtubotFilmSubtitlePrefs(Context context) {
        mPrefs = context.getApplicationContext().getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    /** One remembered choice: on or off, the language (two or three letters, may be empty) and the last track chosen */
    public static final class Entry {
        public final boolean on;
        public final String lang;
        @Nullable
        public final Last last;

        public Entry(boolean on, @Nullable String lang, @Nullable Last last) {
            this.on = on;
            this.lang = lang == null ? "" : lang;
            this.last = last;
        }

        JSONObject toJson() throws JSONException {
            JSONObject json = new JSONObject();
            json.put("on", on);
            json.put("lang", lang);

            if (last != null) {
                JSONObject track = new JSONObject();
                track.put("kind", last.kind);
                track.put("lang", last.lang);
                track.put("release", last.release);
                json.put("last", track);
            } else {
                json.put("last", JSONObject.NULL);
            }

            return json;
        }

        static Entry fromJson(JSONObject json) {
            JSONObject track = json.optJSONObject("last");
            Last last = track == null ? null : new Last(track.optString("kind", ""), track.optString("lang", ""), track.optString("release", ""));

            return new Entry(json.optBoolean("on", true), json.optString("lang", DEFAULT_LANGUAGE), last);
        }
    }

    /** The last track chosen: its source ({@link UtubotFilmTracks#SOURCE_EMBEDDED} or {@link UtubotFilmTracks#SOURCE_ADDON}), its language and a release label */
    public static final class Last {
        public final String kind;
        public final String lang;
        public final String release;

        public Last(String kind, String lang, String release) {
            this.kind = kind == null ? "" : kind;
            this.lang = lang == null ? "" : lang;
            this.release = release == null ? "" : release;
        }
    }

    /**
     * The account default: the one on or off of the whole account, the last one the viewer chose anywhere, in the language they chose
     * (the settings' subtitle language until then). It is the only thing that says whether subtitles come on (UTB-1319).
     */
    public Entry defaultEntry() {
        Entry stored = read().defaultEntry;

        return stored != null ? stored : UNCHOSEN;
    }

    /**
     * What to turn on when a film opens: nothing when subtitles are off for it, else the last track's language and source, or the
     * viewer's language (English when none) from the file's tracks when nothing was chosen yet.
     */
    public static Plan plan(Entry entry) {
        return plan(entry, null);
    }

    /**
     * The same, with the viewer's subtitle language of the settings as the language to turn on when the entry has none of its own.
     */
    public static Plan plan(Entry entry, @Nullable String viewerLanguage) {
        if (!entry.on) {
            return Plan.NONE;
        }

        String language = entry.lang.isEmpty() ? preferredLanguage(viewerLanguage) : entry.lang;
        String source = entry.last != null && !entry.last.lang.isEmpty() ? entry.last.kind : UtubotFilmTracks.SOURCE_EMBEDDED;

        return new Plan(true, language, source);
    }

    /** The language to turn on when nothing was remembered for it: the viewer's subtitle language, then {@link #DEFAULT_LANGUAGE} */
    public static String preferredLanguage(@Nullable String viewerLanguage) {
        String viewer = UtubotSubtitlePicker.normalize(viewerLanguage);

        return viewer.isEmpty() || "und".equals(viewer) ? DEFAULT_LANGUAGE : viewer;
    }

    /** The track to turn on at open: whether subtitles are on, its language and its source */
    public static final class Plan {
        public static final Plan NONE = new Plan(false, "", "");
        public final boolean on;
        public final String language;
        public final String source;

        Plan(boolean on, String language, String source) {
            this.on = on;
            this.language = language;
            this.source = source;
        }
    }

    /** The choice of one series or film, or null when the viewer has not chosen for it (the default applies) */
    @Nullable
    public Entry titleEntry(String titleKey) {
        return read().titles.get(titleKey);
    }

    /**
     * What to turn on for a title while the account default is on: the language and the source of the title's own entry, else its
     * series', else the default's, and the viewer's subtitle language when none of them names one. The title's own {@code on} is read
     * for its language only — turning subtitles off anywhere is the account default's decision, not this title's (UTB-1319).
     */
    public Plan openPlan(String titleKey, @Nullable String seriesKey, @Nullable String viewerLanguage) {
        Entry entry = entryFor(titleKey, seriesKey);

        return plan(new Entry(true, entry.lang, entry.last), viewerLanguage);
    }

    /** The entry of a title: its own, else its series', else the account default, else the unchosen one */
    private Entry entryFor(String titleKey, @Nullable String seriesKey) {
        Document document = read();
        Entry own = document.titles.get(titleKey);

        if (own == null && seriesKey != null && !seriesKey.equals(titleKey)) {
            own = document.titles.get(seriesKey);
        }

        return own != null ? own : document.defaultEntry != null ? document.defaultEntry : UNCHOSEN;
    }

    public void setDefault(Entry entry) {
        Document document = read();
        document.defaultEntry = entry;
        write(document);
    }

    public void setTitle(String titleKey, Entry entry) {
        Document document = read();
        document.titles.put(titleKey, entry);
        write(document);
    }

    /** The whole document as the server keeps it ({@code {"default":{..},"titles":{..}}}), for the sync */
    public String toJson() {
        return toJson(read());
    }

    /** Replaces the local copy with the server's document (the newest copy is the server's when the TV has none) */
    public void replaceWith(String json) {
        Document document = parse(json);

        if (document != null) {
            write(document);
        }
    }

    private Document read() {
        Document document = parse(mPrefs.getString(KEY_DOCUMENT, null));

        return document != null ? document : new Document();
    }

    private void write(Document document) {
        mPrefs.edit().putString(KEY_DOCUMENT, toJson(document)).apply();
    }

    private static String toJson(Document document) {
        try {
            JSONObject json = new JSONObject();
            json.put("default", (document.defaultEntry != null ? document.defaultEntry : UNCHOSEN).toJson());
            JSONObject titles = new JSONObject();

            for (Map.Entry<String, Entry> title : document.titles.entrySet()) {
                titles.put(title.getKey(), title.getValue().toJson());
            }

            json.put("titles", titles);

            return json.toString();
        } catch (JSONException e) {
            throw new IllegalStateException(e);
        }
    }

    @Nullable
    static Document parse(@Nullable String text) {
        if (text == null || text.isEmpty()) {
            return null;
        }

        try {
            JSONObject json = new JSONObject(text);
            Document document = new Document();
            JSONObject defaults = json.optJSONObject("default");

            if (defaults != null) {
                document.defaultEntry = Entry.fromJson(defaults);
            }

            JSONObject titles = json.optJSONObject("titles");

            if (titles != null) {
                Iterator<String> keys = titles.keys();

                while (keys.hasNext()) {
                    String key = keys.next();
                    document.titles.put(key, Entry.fromJson(titles.getJSONObject(key)));
                }
            }

            return document;
        } catch (JSONException e) {
            return null;
        }
    }

    private static final class Document {
        @Nullable
        Entry defaultEntry; // null until the viewer chose: the settings' subtitle language then
        final HashMap<String, Entry> titles = new HashMap<>();
    }
}
