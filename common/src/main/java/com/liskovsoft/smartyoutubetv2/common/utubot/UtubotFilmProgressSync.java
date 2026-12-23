package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;
import android.os.Build;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsProgress.Entry;

import androidx.annotation.Nullable;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Brings this TV's watch progress and the server's together: sends the queued positions in batches, then takes the server's change feed and
 * merges it. A batch the server refuses for good (a 400: a bad id or position) is dropped and logged; one that failed to reach the server
 * stays queued for the next round.
 */
public final class UtubotFilmProgressSync {
    static final int BATCH = 50;
    /** The scheduler's pull is due this long after the last round (a films screen opens its own round at once) */
    public static final long PULL_MIN_AGE_MS = 5 * 60_000L;
    private static final int MAX_ROUNDS = 20;
    private static final Object SYNC_LOCK = new Object();
    private static final ExecutorService IO = Executors.newSingleThreadExecutor();
    private static long sLastRoundMs;

    /** The server's side; the backend client in the app, a fake in tests */
    public interface Source {
        /** Sends the items; returns the conflicts the server parked for them (none when the server has no conflict) */
        List<UtubotProgressConflicts.Conflict> put(List<Entry> items) throws IOException;

        void delete(String id) throws IOException;

        Feed progress(long since) throws IOException;

        /** The conflicts the server still holds for this TV's user, unresolved */
        List<UtubotProgressConflicts.Conflict> conflicts() throws IOException;

        /** Applies the viewer's choice on the server; returns the row the server stored */
        Entry resolve(String id, String choice) throws IOException;

        /** The account's rule for conflicting progress: ask, furthest or newest */
        String conflictMode() throws IOException;
    }

    /** A batch the server refused for good; the batch's entries leave the queue */
    public static final class Refused extends IOException {
        public Refused(String message) {
            super(message);
        }
    }

    /** One page of the change feed */
    public static final class Feed {
        public final long seq;
        public final boolean more;
        public final List<Entry> items;

        public Feed(long seq, boolean more, List<Entry> items) {
            this.seq = seq;
            this.more = more;
            this.items = items;
        }
    }

    private UtubotFilmProgressSync() {
    }

    /**
     * One round. Blocking: call it off the main thread.
     *
     * @return true when this TV's progress changed
     */
    public static boolean sync(UtubotFilmsProgress store, Source source, String deviceName) throws IOException {
        synchronized (SYNC_LOCK) {
            return round(store, source, deviceName);
        }
    }

    /**
     * The label this TV reports for itself, the device of the positions it sends: its model and the first 4 hex characters of the hash of
     * its pairing token (the pairing gives no device id, and the token itself is never sent)
     */
    public static String deviceName(Context context) {
        return deviceLabel(Build.MODEL, UtubotSettings.instance(context).getToken());
    }

    static String deviceLabel(String model, String token) {
        String name = model == null ? "" : model.trim();

        return name + " (" + tokenHashPrefix(token) + ")";
    }

    private static String tokenHashPrefix(String token) {
        try {
            byte[] digest = MessageDigest.getInstance("SHA-256").digest((token == null ? "" : token).getBytes(StandardCharsets.UTF_8));
            StringBuilder hex = new StringBuilder();

            for (byte b : digest) {
                hex.append(String.format(Locale.US, "%02x", b & 0xff));
            }

            return hex.substring(0, 4);
        } catch (NoSuchAlgorithmException e) {
            return "????";
        }
    }

    /** Runs a round unless one ran less than {@code minAgeMs} ago. A failed round is logged and tried at the next one. */
    public static boolean runInApp(Context context, long minAgeMs) {
        UtubotSettings settings = UtubotSettings.instance(context);

        if (settings.getUrl().isEmpty()) {
            return false;
        }

        synchronized (SYNC_LOCK) {
            long now = System.currentTimeMillis();

            if (now - sLastRoundMs < minAgeMs) {
                return false;
            }

            sLastRoundMs = now;
        }

        try {
            UtubotFilmProgressSource source = new UtubotFilmProgressSource(new UtubotClient(settings.getUrl(), settings.getToken()).quiet());
            mirrorConflictMode(settings, source);

            return sync(new UtubotFilmsProgress(context), source, deviceName(context));
        } catch (IOException e) {
            UtubotFilmLog.failed("progress sync", null, e);
            return false;
        }
    }

    /**
     * Keeps this TV's copy of the account's rule in step with the server, which decides; a failed read keeps the copy.
     */
    static void mirrorConflictMode(UtubotSettings settings, Source source) {
        try {
            settings.setFilmsProgressConflict(source.conflictMode());
        } catch (IOException e) {
            UtubotFilmLog.failed("progress rule", null, e);
        }
    }

    /** Sends this TV's changes now, in the background (a pause, a stop, a finish, a removal, a mark) */
    public static void flushAsync(Context context) {
        Context app = context.getApplicationContext();
        IO.execute(() -> runInApp(app, 0));
    }

    private static boolean round(UtubotFilmsProgress store, Source source, String deviceName) throws IOException {
        List<String> due = store.resolveDue();
        Map<String, String> sent = new HashMap<>();
        boolean changed = false;
        List<Entry> pending = store.pending();
        List<Entry> migrated = new ArrayList<>();

        for (Entry entry : pending) {
            if (entry.removed && store.isMigrated(entry.id)) {
                migrated.add(entry);
            }
        }

        if (!migrated.isEmpty()) {
            changed |= pull(store, source);

            for (Entry removal : migrated) {
                if (store.newerThan(removal.id, removal.updatedAt)) {
                    store.clearPending(Collections.singletonList(removal.id), Long.MAX_VALUE);
                }
            }

            pending = store.pending();
        }

        List<Entry> writes = new ArrayList<>();
        List<Entry> removals = new ArrayList<>();

        for (Entry entry : pending) {
            if (entry.removed) {
                removals.add(entry);
            } else if (entry.isWatched() || entry.positionMs >= UtubotFilmsProgress.MIN_RESUME_MS) {
                writes.add(entry);
                sent.put(entry.id, store.snapshot(entry.id));
            } else {
                store.clearPending(Collections.singletonList(entry.id), entry.updatedAt);
            }
        }

        for (int from = 0; from < writes.size(); from += BATCH) {
            List<Entry> batch = new ArrayList<>();

            for (Entry entry : writes.subList(from, Math.min(writes.size(), from + BATCH))) {
                batch.add(new Entry(entry.id, entry.type, entry.titleId, entry.name, entry.poster, entry.season, entry.episode, entry.positionMs,
                        entry.durationMs, entry.updatedAt, deviceName, false, 0, store.baseOf(entry.id)));
            }

            List<UtubotProgressConflicts.Conflict> parked = null;
            boolean refused = false;

            try {
                parked = source.put(batch);
            } catch (Refused e) {
                refused = true;
                UtubotFilmLog.skipped("progress send", "batch of " + batch.size() + " refused: the server does not take these positions");
            }

            for (Entry entry : batch) {
                store.clearPending(Collections.singletonList(entry.id), entry.updatedAt);
            }

            if (!refused) {
                List<String> passed = passedConflicts(store, batch);
                changed |= parkConflicts(store, parked, batch);
                changed |= dropPassedConflicts(store, source, passed, sent);
            }
        }

        for (Entry removal : removals) {
            try {
                source.delete(removal.id);
            } catch (Refused e) {
                UtubotFilmLog.skipped("progress removal", "the server refused a removal: it is dropped");
            }

            store.clearPending(Collections.singletonList(removal.id), removal.updatedAt);
        }

        changed |= pull(store, source);
        changed |= reconcileConflicts(store, source);
        changed |= retryDueResolves(store, source, due, sent);

        return changed;
    }

    /**
     * The pending conflicts this TV's sent write has passed: the write is at least as far as both parked positions, so the conflict is over
     * and the furthest row is kept. The server may park the write again (its base is still the one the conflict was parked from); the
     * furthest resolve then takes the larger of the parked write, the parked row and the current row, so the position is not lost.
     */
    private static List<String> passedConflicts(UtubotFilmsProgress store, List<Entry> batch) {
        List<String> ids = new ArrayList<>();

        for (Entry entry : batch) {
            UtubotProgressConflicts.Conflict conflict = store.conflicts().get(entry.id);

            if (conflict != null && UtubotProgressConflicts.passes(entry, conflict)) {
                ids.add(entry.id);
            }
        }

        return ids;
    }

    private static boolean dropPassedConflicts(UtubotFilmsProgress store, Source source, List<String> ids, Map<String, String> sent) {
        boolean changed = false;

        for (String id : ids) {
            changed |= resolvePassed(store, source, id, sent.get(id));
        }

        return changed;
    }

    /**
     * Resolves one passed conflict as Furthest. A network failure keeps the id due, so the next round sends it again; a refusal for good
     * drops the due mark and leaves the conflict for the viewer.
     */
    private static boolean resolvePassed(UtubotFilmsProgress store, Source source, String id, @Nullable String before) {
        try {
            store.takeResolved(id, before, source.resolve(id, UtubotProgressConflicts.CHOICE_FURTHEST));
        } catch (Refused e) {
            store.clearResolveDue(id);
            UtubotFilmLog.skipped("progress conflict", "the server refused the furthest resolve");

            return false;
        } catch (IOException e) {
            store.markResolveDue(id);
            UtubotFilmLog.failed("progress conflict", null, e);

            return false;
        }

        return true;
    }

    /**
     * The conflicts whose automatic resolve failed on the network, due at the start of the round: sent again after this round's writes and
     * removals went out, while the local row still passes them. The row compared is the one sent this round, else the one stored now.
     */
    private static boolean retryDueResolves(UtubotFilmsProgress store, Source source, List<String> due, Map<String, String> sent) {
        boolean changed = false;

        for (String id : due) {
            UtubotProgressConflicts.Conflict conflict = store.conflicts().get(id);
            Entry local = store.get(id);

            if (conflict == null || local == null || !UtubotProgressConflicts.passes(local, conflict)) {
                store.clearResolveDue(id);
                continue;
            }

            changed |= resolvePassed(store, source, id, sent.containsKey(id) ? sent.get(id) : store.snapshot(id));
        }

        return changed;
    }

    /**
     * Keeps the conflicts the server reported in a batch. A sent write that was not parked is the server's copy now, so it becomes the base of
     * the id's next write; a parked one keeps its base, since the server's row is still the other copy.
     */
    private static boolean parkConflicts(UtubotFilmsProgress store, @Nullable List<UtubotProgressConflicts.Conflict> parked, List<Entry> batch) {
        List<String> parkedIds = new ArrayList<>();

        for (UtubotProgressConflicts.Conflict conflict : parked == null ? Collections.<UtubotProgressConflicts.Conflict>emptyList() : parked) {
            store.conflicts().add(conflict);
            parkedIds.add(conflict.id);
        }

        for (Entry entry : batch) {
            if (!parkedIds.contains(entry.id)) {
                store.setBase(entry.id, entry.updatedAt);
            }
        }

        return !parkedIds.isEmpty();
    }

    /**
     * Takes the server's list of unresolved conflicts: what the server holds is what this TV shows. Conflicts the server no longer
     * lists (resolved on another device) leave this TV's list.
     */
    private static boolean reconcileConflicts(UtubotFilmsProgress store, Source source) throws IOException {
        List<UtubotProgressConflicts.Conflict> open = source.conflicts();
        int before = store.conflicts().pending().size();
        store.conflicts().replace(open);

        return store.conflicts().pending().size() != before;
    }

    /** Takes the server's change feed after the stored cursor, page by page, and merges it */
    private static boolean pull(UtubotFilmsProgress store, Source source) throws IOException {
        boolean changed = false;
        long since = store.seq();

        for (int round = 0; round < MAX_ROUNDS; round++) {
            Feed feed = source.progress(since);

            for (Entry item : feed.items) {
                changed |= store.merge(item);
            }

            since = feed.more ? newestSeq(feed.items, since) : Math.max(feed.seq, since);
            store.setSeq(since);

            if (!feed.more) {
                break;
            }
        }

        return changed;
    }

    private static long newestSeq(List<Entry> items, long fallback) {
        long seq = fallback;

        for (Entry item : items) {
            seq = Math.max(seq, item.seq);
        }

        return seq;
    }
}
