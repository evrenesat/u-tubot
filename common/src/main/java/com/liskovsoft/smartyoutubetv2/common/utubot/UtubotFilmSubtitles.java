package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;
import android.content.SharedPreferences;

import androidx.annotation.Nullable;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.File;
import java.util.ArrayList;
import java.util.List;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * The subtitles of a film from the internet: the list the backend builds from the Stremio OpenSubtitles add-on (the same client and cache
 * as the film cuts), the file as WebVTT, a shifted copy for the viewer's delay, and the choice kept per title.
 */
public final class UtubotFilmSubtitles {
    /** The id of the text track of an internet subtitle: a caption track id, so the track selector picks it by its id (see TrackSelectorManager), and not one of the HQ captions of a video */
    public static final String TRACK_PREFIX = UtubotCaptions.TRACK_ID_PREFIX + "film:";
    public static final long DELAY_LIMIT_MS = 60_000;
    private static final String DIR = "utubot_film_subtitles";
    private static final String PREFS = "utubot_film_subtitles";
    private static final Pattern VTT_TIME = Pattern.compile("(?:(\\d+):)?(\\d{2}):(\\d{2})\\.(\\d{3})");

    private UtubotFilmSubtitles() {
    }

    /** One subtitle the backend offers for the stream */
    public static final class External {
        public final String id;
        public final String lang;
        public final String name;
        public final double score;
        public final boolean best;

        public External(String id, String lang, String name, double score, boolean best) {
            this.id = id;
            this.lang = lang;
            this.name = name;
            this.score = score;
            this.best = best;
        }
    }

    /**
     * What the viewer picked for a title: nothing, one of the file's tracks, or a subtitle from the internet, with its delay and — when
     * the server synced it to the film's audio — the offset and scale the sync gave (a synced choice is applied with
     * {@link #retimeVtt}, every cue time = scale * time + offset).
     */
    public static final class Choice {
        public static final String OFF = "off";
        public static final String EMBEDDED = "embedded";
        public static final String EXTERNAL = "external";
        public final String kind;
        public final String id;
        public final String lang;
        public final long delayMs;
        /** The offset the server's sync gave, 0 when the choice was never synced */
        public final long syncMs;
        /** The scale the server's sync gave, 1 when the choice was never synced */
        public final double syncScale;

        public Choice(String kind, @Nullable String id, @Nullable String lang, long delayMs) {
            this(kind, id, lang, delayMs, 0, 1);
        }

        public Choice(String kind, @Nullable String id, @Nullable String lang, long delayMs, long syncMs, double syncScale) {
            this.kind = kind;
            this.id = id == null ? "" : id;
            this.lang = lang == null ? "" : lang;
            this.delayMs = Math.max(-DELAY_LIMIT_MS, Math.min(DELAY_LIMIT_MS, delayMs));
            this.syncMs = syncMs;
            this.syncScale = syncScale;
        }

        public Choice withDelay(long delayMs) {
            return new Choice(kind, id, lang, delayMs, syncMs, syncScale);
        }

        public Choice withSync(long syncMs, double syncScale) {
            return new Choice(kind, id, lang, delayMs, syncMs, syncScale);
        }

        public Choice withoutSync() {
            return new Choice(kind, id, lang, delayMs, 0, 1);
        }

        /** Whether the sync gave this choice an offset or a scale to apply */
        public boolean hasSync() {
            return syncMs != 0 || syncScale != 1;
        }

        public String encode() {
            return kind + "\t" + id + "\t" + lang + "\t" + delayMs + "\t" + syncMs + "\t" + syncScale;
        }

        @Nullable
        public static Choice decode(@Nullable String text) {
            if (text == null) {
                return null;
            }

            String[] parts = text.split("\t", -1);

            if (parts.length != 4 && parts.length != 6) {
                return null;
            }

            if (!(OFF.equals(parts[0]) || EMBEDDED.equals(parts[0]) || EXTERNAL.equals(parts[0]))) {
                return null;
            }

            try {
                if (parts.length == 4) { // stored before the sync: no sync
                    return new Choice(parts[0], parts[1], parts[2], Long.parseLong(parts[3]));
                }

                return new Choice(parts[0], parts[1], parts[2], Long.parseLong(parts[3]), Long.parseLong(parts[4]),
                        Double.parseDouble(parts[5]));
            } catch (NumberFormatException e) {
                return null;
            }
        }
    }

    /** The backend's list ({@code {"subtitles":[...]}}), in its order: the viewer's language, then English, best release match first */
    public static List<External> parse(String json) throws JSONException {
        List<External> list = new ArrayList<>();
        JSONArray items = new JSONObject(json).optJSONArray("subtitles");

        for (int i = 0; items != null && i < items.length(); i++) {
            JSONObject item = items.getJSONObject(i);
            String id = item.optString("id", "");

            if (!id.isEmpty()) {
                list.add(new External(id, item.optString("lang", ""), item.optString("name", ""), item.optDouble("score", 0), item.optBoolean("best", false)));
            }
        }

        return list;
    }

    /** A WebVTT file with every cue time rescaled and moved: new time = {@code scale * old + offsetMs} (positive offset: later); a cue
     * that ends up before the start is moved to zero */
    public static String retimeVtt(String vtt, long offsetMs, double scale) {
        if (offsetMs == 0 && scale == 1) {
            return vtt;
        }

        StringBuilder out = new StringBuilder(vtt.length());

        for (String line : vtt.split("\n", -1)) {
            out.append(line.contains("-->") ? retimeLine(line, offsetMs, scale) : line).append('\n');
        }

        out.setLength(Math.max(0, out.length() - 1));

        return out.toString();
    }

    /** A WebVTT file with every cue moved by {@code delayMs} (the scale 1 case of {@link #retimeVtt}) */
    public static String shiftVtt(String vtt, long delayMs) {
        return retimeVtt(vtt, delayMs, 1);
    }

    private static String retimeLine(String line, long offsetMs, double scale) {
        Matcher matcher = VTT_TIME.matcher(line);
        StringBuffer out = new StringBuffer();

        while (matcher.find()) {
            long hours = matcher.group(1) == null ? 0 : Long.parseLong(matcher.group(1));
            long ms = ((hours * 60 + Long.parseLong(matcher.group(2))) * 60 + Long.parseLong(matcher.group(3))) * 1000 + Long.parseLong(matcher.group(4));
            matcher.appendReplacement(out, format(Math.max(0, Math.round(scale * ms) + offsetMs)));
        }

        matcher.appendTail(out);

        return out.toString();
    }

    static String format(long ms) {
        return String.format(java.util.Locale.US, "%02d:%02d:%02d.%03d", ms / 3_600_000, ms / 60_000 % 60, ms / 1000 % 60, ms % 1000);
    }

    /**
     * The subtitle a film opens with, without asking the server: the viewer's pick when its file is on the TV, else the subtitle this
     * release ended up with last time in the language the account asks now, when its file is on the TV. Null when neither is there, for
     * a pick that is a track of the file or off, and when subtitles are off: the controller then resolves one while the film plays and
     * the source is opened once more for it (UTB-1247), which is the pause this keeps off a film that was played before (UTB-1654).
     *
     * @param viewerLanguage the viewer's subtitle language of the settings, for the account's plan
     */
    @Nullable
    public static Choice carriedChoice(Context context, UtubotFilmPlay film, @Nullable String viewerLanguage) {
        if (context == null || film == null || film.progressId.isEmpty()) {
            return null;
        }

        UtubotFilmSubtitlePrefs prefs = new UtubotFilmSubtitlePrefs(context);

        if (!prefs.defaultEntry().on) {
            return null;
        }

        Store store = new Store(context);
        Choice pick = store.get(film.progressId);

        if (pick == null && !film.titleId.equals(film.progressId)) {
            pick = store.get(film.titleId);
        }

        String language;

        if (pick != null) {
            if (Choice.OFF.equals(pick.kind)) {
                return null; // the viewer turned this title's subtitles off: nothing from the internet is carried over it
            }

            if (!Choice.EXTERNAL.equals(pick.kind)) {
                return null; // the viewer chose a track of the file: no subtitle from the internet to carry
            }

            if (!pick.id.isEmpty()) {
                return onTelevision(context, film, pick) ? pick : null;
            }

            language = pick.lang; // a series' entry names the language only, its release's own subtitle is resolved below
        } else {
            UtubotFilmSubtitlePrefs.Plan plan = prefs.openPlan(film.progressId, film.titleId, viewerLanguage);

            if (!plan.on) {
                return null;
            }

            language = plan.language;
        }

        if (language.isEmpty()) {
            return null;
        }

        Choice resolved = Resolved.get(context, film.progressId, language);

        return resolved != null && onTelevision(context, film, resolved) ? resolved : null;
    }

    private static boolean onTelevision(Context context, UtubotFilmPlay film, Choice choice) {
        return file(context, film.videoId(), choice).isFile();
    }

    /**
     * The subtitle a release ended up with in one language: its id, its language and its delay, kept when the controller applies one it
     * resolved from the list (the viewer's own pick is kept by {@link Store}). The next play of the release then carries that file in
     * its first source instead of resolving and merging one while it plays (UTB-1654).
     */
    public static final class Resolved {
        private static final String PREFIX = "resolved|";
        private final SharedPreferences mPrefs;

        public Resolved(Context context) {
            mPrefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        }

        @Nullable
        public static Choice get(Context context, String releaseId, String language) {
            return new Resolved(context).read(releaseId, language);
        }

        public static void set(Context context, String releaseId, String language, Choice choice) {
            new Resolved(context).write(releaseId, language, choice);
        }

        @Nullable
        private Choice read(String releaseId, String language) {
            Choice choice = Choice.decode(mPrefs.getString(key(releaseId, language), null));

            return choice != null && Choice.EXTERNAL.equals(choice.kind) && !choice.id.isEmpty() ? choice : null;
        }

        private void write(String releaseId, String language, Choice choice) {
            mPrefs.edit().putString(key(releaseId, language), choice.encode()).apply();
        }

        private static String key(String releaseId, String language) {
            return PREFIX + releaseId + "|" + UtubotSubtitlePicker.normalize(language);
        }
    }

    /**
     * Where a subtitle of a release is kept after it was downloaded, with its delay and its sync applied: the name carries both, so a
     * synced copy and the plain one are different files and each is found on its own.
     */
    public static File file(Context context, String releaseId, Choice choice) {
        return file(context, releaseId, choice.id, choice.delayMs, choice.syncMs, choice.syncScale);
    }

    public static File file(Context context, String releaseId, String subtitleId, long delayMs) {
        return file(context, releaseId, subtitleId, delayMs, 0, 1);
    }

    private static File file(Context context, String releaseId, String subtitleId, long delayMs, long syncMs, double syncScale) {
        File dir = new File(new File(context.getCacheDir(), DIR), releaseId);
        StringBuilder name = new StringBuilder(safe(subtitleId));

        if (delayMs != 0) {
            name.append('.').append(delayMs);
        }

        if (syncMs != 0 || syncScale != 1) {
            name.append(".sync").append(syncMs);

            if (syncScale != 1) {
                name.append('@').append(syncScale);
            }
        }

        return new File(dir, name + ".vtt");
    }

    private static String safe(String text) {
        return text.replaceAll("[^A-Za-z0-9_.-]", "_");
    }

    /** The choice per title, on this TV: the release's own key and, for an episode, the series' (see UtubotFilmSubtitlesController) */
    public static final class Store {
        private final SharedPreferences mPrefs;

        public Store(Context context) {
            mPrefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        }

        @Nullable
        public Choice get(String titleKey) {
            return Choice.decode(mPrefs.getString(titleKey, null));
        }

        public void set(String titleKey, Choice choice) {
            mPrefs.edit().putString(titleKey, choice.encode()).apply();
        }
    }
}
