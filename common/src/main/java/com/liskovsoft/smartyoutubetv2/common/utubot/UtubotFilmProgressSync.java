package com.liskovsoft.smartyoutubetv2.common.utubot;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsProgress.Entry;

import java.io.IOException;
import java.util.ArrayList;
import java.util.List;

/**
 * Brings this TV's watch progress and the server's together: sends the queued positions in batches, then takes the server's change feed and
 * merges it. A batch the server refuses for good (a 400: a bad id or position) is dropped and logged; one that failed to reach the server
 * stays queued for the next round.
 */
public final class UtubotFilmProgressSync {
    static final int BATCH = 50;
    private static final int MAX_ROUNDS = 20;
    private static final Object SYNC_LOCK = new Object();

    /** The server's side; the backend client in the app, a fake in tests */
    public interface Source {
        void put(List<Entry> items) throws IOException;

        Feed progress(long since) throws IOException;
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

    private static boolean round(UtubotFilmsProgress store, Source source, String deviceName) throws IOException {
        List<Entry> pending = store.pending();

        for (int from = 0; from < pending.size(); from += BATCH) {
            List<Entry> batch = new ArrayList<>();
            long newest = 0;
            List<String> ids = new ArrayList<>();

            for (Entry entry : pending.subList(from, Math.min(pending.size(), from + BATCH))) {
                batch.add(new Entry(entry.id, entry.type, entry.titleId, entry.name, entry.poster, entry.season, entry.episode, entry.positionMs,
                        entry.durationMs, entry.updatedAt, deviceName, entry.removed, 0));
                ids.add(entry.id);
                newest = Math.max(newest, entry.updatedAt);
            }

            try {
                source.put(batch);
            } catch (Refused e) {
                UtubotFilmLog.skipped("progress send", "batch of " + batch.size() + " refused: the server does not take these positions");
            }

            store.clearPending(ids, newest);
        }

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
