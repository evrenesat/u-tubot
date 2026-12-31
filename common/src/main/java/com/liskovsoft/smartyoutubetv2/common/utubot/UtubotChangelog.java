package com.liskovsoft.smartyoutubetv2.common.utubot;

import androidx.annotation.Nullable;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import com.liskovsoft.sharedutils.rx.RxHelper;

import java.io.IOException;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Date;
import java.util.List;
import java.util.LinkedHashSet;
import java.util.Locale;
import java.util.Set;
import java.util.TimeZone;
import java.util.regex.Pattern;

import io.reactivex.Observable;

/**
 * The two version histories of the backend (`GET /v1/changelog?kind=app|backend`, ai/CONTRACT.md): the app's versions with their
 * release time and notes, and the backend's deploys with their time and what changed. Shown on the TV as plain, scrolling text.
 */
public final class UtubotChangelog {
    public static final String KIND_APP = "app";
    public static final String KIND_BACKEND = "backend";
    private static final String GROUP_FEATURES = "features";
    private static final String GROUP_FIXES = "fixes";
    private static final String DATE_FORMAT = "yyyy-MM-dd HH:mm";
    private static final String HEADING_NEW = "New";
    private static final String HEADING_FIXED = "Fixed";
    private static final String HEADING_CHANGED = "Changed";
    /** The label the backend writes in front of a line; the heading says it already */
    private static final Pattern LABEL = Pattern.compile("^(New|Fixed|Changed):\\s*");
    private static final Pattern NOT_A_CHANGE = Pattern.compile("^(Maintenance only|\\+ \\d+ smaller fixes?)$");

    public static final class Entry {
        public final String version;
        /** 0: unknown */
        public final long atMs;
        /** [group, text] pairs in the order of the backend */
        public final List<String[]> changes;

        public Entry(String version, long atMs, List<String[]> changes) {
            this.version = version;
            this.atMs = atMs;
            this.changes = Collections.unmodifiableList(changes);
        }
    }

    /** Where the two answers come from; the backend client in the app, a fake in tests */
    public interface Source {
        String json(String kind) throws IOException;
    }

    private UtubotChangelog() {
    }

    /**
     * Both histories, [app, backend], read in the background and delivered on the main thread. It has to go through
     * {@link RxHelper#fromCallable}: a plain {@code Observable.fromCallable} runs the request on the thread that subscribes (the
     * main one on the TV), which fails with NetworkOnMainThreadException before any request leaves the device.
     */
    public static Observable<List<List<Entry>>> observeBoth(Source source) {
        return RxHelper.fromCallable(() -> {
            List<List<Entry>> both = new ArrayList<>();
            both.add(parse(source.json(KIND_APP)));
            both.add(parse(source.json(KIND_BACKEND)));

            return both;
        });
    }

    /**
     * The entries of an answer, newest first as the backend sends them
     */
    public static List<Entry> parse(String json) throws JSONException {
        JSONArray items = new JSONObject(json).optJSONArray("entries");
        List<Entry> entries = new ArrayList<>();

        for (int i = 0; items != null && i < items.length(); i++) {
            JSONObject item = items.optJSONObject(i);

            if (item == null || item.optString("version", "").isEmpty()) {
                continue;
            }

            List<String[]> changes = new ArrayList<>();
            JSONArray array = item.optJSONArray("changes");

            for (int j = 0; array != null && j < array.length(); j++) {
                JSONObject change = array.optJSONObject(j);
                String text = change != null ? change.optString("text", "").trim() : "";

                if (!text.isEmpty()) {
                    changes.add(new String[]{change.optString("group", "other"), text});
                }
            }

            entries.add(new Entry(item.getString("version"), (long) (item.optDouble("at", 0) * 1000), changes));
        }

        return entries;
    }

    /**
     * The time of a release or deploy, e.g. 2026-11-25 10:00, in the device's time zone; empty when unknown
     */
    public static String formatTime(long atMs, TimeZone zone) {
        if (atMs <= 0) {
            return "";
        }

        SimpleDateFormat format = new SimpleDateFormat(DATE_FORMAT, Locale.US);
        format.setTimeZone(zone);

        return format.format(new Date(atMs));
    }

    /**
     * The row of the list: version and time
     */
    public static String title(String label, Entry entry, TimeZone zone) {
        String time = formatTime(entry.atMs, zone);

        return time.isEmpty() ? label + " " + entry.version : label + " " + entry.version + " - " + time;
    }

    /**
     * What the text view shows: the time, then the changes under New, Fixed and Changed
     */
    public static String text(Entry entry, TimeZone zone, String none) {
        StringBuilder text = new StringBuilder();
        String time = formatTime(entry.atMs, zone);

        if (!time.isEmpty()) {
            text.append(time).append("\n\n");
        }

        StringBuilder body = new StringBuilder();
        appendGroup(body, entry.changes, GROUP_FEATURES, HEADING_NEW);
        appendGroup(body, entry.changes, GROUP_FIXES, HEADING_FIXED);
        appendGroup(body, entry.changes, null, HEADING_CHANGED);

        return text.append(body.length() == 0 ? none : body.toString()).toString().trim();
    }

    /**
     * The lines the owner can read for an entry as [word, line] pairs: features under New, fixes under Fixed, the rest under
     * Changed, in that order; labels removed, filler lines and repeated lines left out
     */
    public static List<String[]> visibleLines(Entry entry) {
        List<String[]> lines = new ArrayList<>();
        Set<String> written = new LinkedHashSet<>();
        appendVisible(lines, written, entry.changes, GROUP_FEATURES, HEADING_NEW);
        appendVisible(lines, written, entry.changes, GROUP_FIXES, HEADING_FIXED);
        appendVisible(lines, written, entry.changes, null, HEADING_CHANGED);

        return lines;
    }

    private static void appendVisible(List<String[]> lines, Set<String> written, List<String[]> changes, String group,
                                      String heading) {
        for (String[] change : changes) {
            boolean isMine = group != null ? group.equals(change[0]) : !GROUP_FEATURES.equals(change[0]) && !GROUP_FIXES.equals(change[0]);

            String line = LABEL.matcher(change[1]).replaceFirst("");

            if (!isMine || NOT_A_CHANGE.matcher(line).matches() || !written.add(line)) {
                continue;
            }

            lines.add(new String[]{heading, line});
        }
    }

    /**
     * Everything that is new since the version last seen, in one text: the versions after {@code seen} up to and including
     * {@code installed}, under New, Fixed and Changed, a line that several versions share once. Null when the owner has nothing
     * to read (no version in between, or only empty ones): the caller shows no dialog then.
     *
     * @param header the first line, e.g. "Changes since 0.3.200"
     */
    @Nullable
    public static String textSince(List<Entry> entries, String seen, String installed, String header) {
        List<String[]> changes = new ArrayList<>();

        for (Entry entry : entries) {
            if (compareVersions(entry.version, seen) > 0 && compareVersions(entry.version, installed) <= 0) {
                changes.addAll(entry.changes);
            }
        }

        StringBuilder body = new StringBuilder();
        appendGroup(body, changes, GROUP_FEATURES, HEADING_NEW);
        appendGroup(body, changes, GROUP_FIXES, HEADING_FIXED);
        appendGroup(body, changes, null, HEADING_CHANGED);

        return body.length() == 0 ? null : header + "\n\n" + body.toString().trim();
    }

    /**
     * Compares version names like 0.3.9 and 0.3.10 number by number; a part that is not a number counts as 0
     */
    public static int compareVersions(String a, String b) {
        String[] left = a.split("[.+-]");
        String[] right = b.split("[.+-]");

        for (int i = 0; i < Math.max(left.length, right.length); i++) {
            int x = i < left.length ? number(left[i]) : 0;
            int y = i < right.length ? number(right[i]) : 0;

            if (x != y) {
                return x < y ? -1 : 1;
            }
        }

        return 0;
    }

    private static int number(String part) {
        try {
            return Integer.parseInt(part);
        } catch (NumberFormatException e) {
            return 0;
        }
    }

    private static void appendGroup(StringBuilder text, List<String[]> changes, String group, String heading) {
        boolean isHeadingWritten = false;
        Set<String> written = new LinkedHashSet<>();

        for (String[] change : changes) {
            boolean isMine = group != null ? group.equals(change[0]) : !GROUP_FEATURES.equals(change[0]) && !GROUP_FIXES.equals(change[0]);

            String line = LABEL.matcher(change[1]).replaceFirst("");

            if (!isMine || NOT_A_CHANGE.matcher(line).matches() || !written.add(line)) {
                continue;
            }

            if (!isHeadingWritten) {
                text.append(heading).append("\n");
                isHeadingWritten = true;
            }

            text.append("- ").append(line).append("\n");
        }

        if (isHeadingWritten) {
            text.append("\n");
        }
    }

    /**
     * The entry of an installed version name, e.g. 0.3.5; null when the history has none
     */
    public static Entry find(List<Entry> entries, String versionName) {
        for (Entry entry : entries) {
            if (entry.version.equals(versionName)) {
                return entry;
            }
        }

        return null;
    }
}
