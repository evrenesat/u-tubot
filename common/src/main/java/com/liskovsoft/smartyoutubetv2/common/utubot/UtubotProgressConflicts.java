package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.SharedPreferences;

import androidx.annotation.Nullable;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsProgress.Entry;

import org.json.JSONException;
import org.json.JSONObject;

import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Calendar;
import java.util.Collections;
import java.util.Comparator;
import java.util.List;
import java.util.Locale;
import java.util.Set;

/**
 * The progress conflicts the server parked for this user: two TVs (or Stremio) changed the same title from the same base and the
 * positions differ. The pending ones are kept on this TV until the viewer answers; the choice itself is the pure logic here
 * (the default, the three options and their labels), the dialog only shows it.
 */
public final class UtubotProgressConflicts {
    public static final String MODE_ASK = "ask";
    public static final String MODE_FURTHEST = "furthest";
    public static final String MODE_NEWEST = "newest";

    public static final String CHOICE_FURTHEST = "furthest";
    public static final String CHOICE_MINE = "mine";
    public static final String CHOICE_THEIRS = "theirs";

    /** The small mark on a Continue watching card whose title has an unanswered conflict */
    public static final String BADGE = "\u25CF";

    private static final String KEY_MINE = "mine";
    private static final String KEY_THEIRS = "theirs";
    private static final String KEY_CREATED = "created";
    private static final long DAY_MS = 24L * 60 * 60 * 1000;

    /** One parked conflict: the incoming write of this TV or Stremio (mine) and the stored row (theirs) */
    public static final class Conflict {
        public final String id;
        public final Entry mine;
        public final Entry theirs;
        public final long createdMs;

        public Conflict(String id, Entry mine, Entry theirs, long createdMs) {
            this.id = id;
            this.mine = mine;
            this.theirs = theirs;
            this.createdMs = createdMs;
        }

        /** The title's name, from the stored row when the incoming one has none */
        public String name() {
            return mine.name.isEmpty() ? theirs.name : mine.name;
        }
    }

    /** One answer the dialog offers: the choice sent to the server, its label and the position it gives */
    public static final class Option {
        public final String choice;
        public final String label;
        public final Entry entry;

        Option(String choice, String label, Entry entry) {
            this.choice = choice;
            this.label = label;
            this.entry = entry;
        }
    }

    private final SharedPreferences mPrefs;

    UtubotProgressConflicts(SharedPreferences prefs) {
        mPrefs = prefs;
    }

    /** The pending conflicts, the oldest first */
    public List<Conflict> pending() {
        List<Conflict> conflicts = new ArrayList<>();

        for (String id : mPrefs.getAll().keySet()) {
            Conflict conflict = get(id);

            if (conflict != null) {
                conflicts.add(conflict);
            }
        }

        Collections.sort(conflicts, new Comparator<Conflict>() {
            @Override
            public int compare(Conflict a, Conflict b) {
                return a.createdMs != b.createdMs ? Long.compare(a.createdMs, b.createdMs) : a.id.compareTo(b.id);
            }
        });

        return conflicts;
    }

    /** The pending conflict of a title, null when there is none */
    @Nullable
    public Conflict get(String id) {
        String text = mPrefs.getString(id, null);

        if (text == null) {
            return null;
        }

        try {
            JSONObject json = new JSONObject(text);
            Entry mine = UtubotFilmsProgress.parse(id, json.optString(KEY_MINE, null));
            Entry theirs = UtubotFilmsProgress.parse(id, json.optString(KEY_THEIRS, null));

            return mine == null || theirs == null ? null : new Conflict(id, mine, theirs, json.optLong(KEY_CREATED, 0));
        } catch (JSONException e) {
            return null;
        }
    }

    public boolean has(String id) {
        return mPrefs.contains(id);
    }

    /** Keeps a conflict the server reported; a conflict already pending keeps its first time */
    public void add(Conflict conflict) {
        if (conflict == null || conflict.id == null || conflict.id.isEmpty() || conflict.mine == null || conflict.theirs == null) {
            return;
        }

        long created = has(conflict.id) ? get(conflict.id).createdMs : conflict.createdMs;

        try {
            JSONObject json = new JSONObject()
                    .put(KEY_MINE, UtubotFilmsProgress.toJson(conflict.mine).toString())
                    .put(KEY_THEIRS, UtubotFilmsProgress.toJson(conflict.theirs).toString())
                    .put(KEY_CREATED, created);
            mPrefs.edit().putString(conflict.id, json.toString()).apply();
        } catch (JSONException e) {
            mPrefs.edit().remove(conflict.id).apply();
        }
    }

    /** Replaces the pending list with what the server reports as unresolved; times of the ones kept stay */
    public void replace(List<Conflict> reported) {
        List<String> ids = new ArrayList<>();

        for (Conflict conflict : reported) {
            ids.add(conflict.id);
        }

        for (String id : new ArrayList<>(mPrefs.getAll().keySet())) {
            if (!ids.contains(id)) {
                remove(id);
            }
        }

        for (Conflict conflict : reported) {
            add(conflict);
        }
    }

    public void remove(String id) {
        mPrefs.edit().remove(id).apply();
    }

    /**
     * The further position: a finished title counts as the further (a watched mark is stored as position 1 of 1, so it must not lose to
     * a position), then the larger position, then the newer write on a tie.
     */
    public static Entry furthest(Entry mine, Entry theirs) {
        if (mine.isWatched() != theirs.isWatched()) {
            return mine.isWatched() ? mine : theirs;
        }

        if (mine.positionMs != theirs.positionMs) {
            return mine.positionMs > theirs.positionMs ? mine : theirs;
        }

        return mine.updatedAt >= theirs.updatedAt ? mine : theirs;
    }

    /**
     * Whether a write of this TV has passed a conflict: it is watched, or it is at least as far as both parked positions while neither
     * parked side is watched. Such a conflict is over: the furthest row is what the server keeps.
     */
    public static boolean passes(Entry write, Conflict conflict) {
        if (write.isWatched()) {
            return true;
        }

        return !conflict.mine.isWatched() && !conflict.theirs.isWatched()
                && write.positionMs >= Math.max(conflict.mine.positionMs, conflict.theirs.positionMs);
    }

    /**
     * The three answers in the order the dialog shows them: Furthest (focused by default), This TV (the incoming write), Other (the stored row).
     * The labels read "Furthest: 41:20 (TCL 55C805, today 20:40)".
     */
    public static List<Option> options(Conflict conflict, long nowMs, String furthestPrefix, String thisTvPrefix, String otherPrefix) {
        Entry further = furthest(conflict.mine, conflict.theirs);
        List<Option> options = new ArrayList<>();
        options.add(new Option(CHOICE_FURTHEST, label(furthestPrefix, further, nowMs), further));
        options.add(new Option(CHOICE_MINE, label(thisTvPrefix, conflict.mine, nowMs), conflict.mine));
        options.add(new Option(CHOICE_THEIRS, label(otherPrefix, conflict.theirs, nowMs), conflict.theirs));

        return options;
    }

    /**
     * The conflict to show next: the oldest pending one that is not snoozed (Back closed it for now). Nothing while a resolve runs, so an
     * answer is never shown again before its request is done. Null when there is nothing to show.
     */
    @Nullable
    public static Conflict nextToShow(List<Conflict> pending, Set<String> snoozed, boolean resolving) {
        if (resolving) {
            return null;
        }

        for (Conflict conflict : pending) {
            if (!snoozed.contains(conflict.id)) {
                return conflict;
            }
        }

        return null;
    }

    /**
     * The rule a viewer's answer sets when "Remember my choice" is on: only the Furthest answer remembers (the rule becomes furthest). This TV
     * and Other are one-time answers and never change the rule; a null means no change.
     */
    @Nullable
    public static String rememberedRule(String choice, boolean remember) {
        return remember && CHOICE_FURTHEST.equals(choice) ? MODE_FURTHEST : null;
    }

    /** "Furthest: 41:20 (TCL 55C805, today 20:40)"; without a device, "(today 20:40)" */
    static String label(String prefix, Entry entry, long nowMs) {
        String device = entry.device.isEmpty() ? "" : entry.device + ", ";

        return prefix + ": " + UtubotFilmsProgress.clock(entry.positionMs) + " (" + device + when(entry.updatedAt, nowMs) + ")";
    }

    /** "today 20:40", "yesterday 09:05", or "3 Dec 20:40" for an older write (local time) */
    static String when(long updatedMs, long nowMs) {
        Calendar at = Calendar.getInstance();
        at.setTimeInMillis(updatedMs);
        String time = String.format(Locale.US, "%02d:%02d", at.get(Calendar.HOUR_OF_DAY), at.get(Calendar.MINUTE));

        if (sameDay(updatedMs, nowMs)) {
            return "today " + time;
        }

        if (sameDay(updatedMs, nowMs - DAY_MS)) {
            return "yesterday " + time;
        }

        return new SimpleDateFormat("d MMM", Locale.US).format(at.getTime()) + " " + time;
    }

    private static boolean sameDay(long a, long b) {
        Calendar first = Calendar.getInstance();
        first.setTimeInMillis(a);
        Calendar second = Calendar.getInstance();
        second.setTimeInMillis(b);

        return first.get(Calendar.YEAR) == second.get(Calendar.YEAR) && first.get(Calendar.DAY_OF_YEAR) == second.get(Calendar.DAY_OF_YEAR);
    }
}
