package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmStates.Entry;

import java.io.IOException;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Brings this TV's film states and the server's together: sends the queued changes, then takes the server's change feed. A change the server
 * refuses for good (a title id that is not an IMDb id) is dropped; one that failed to reach the server stays queued for the next round.
 */
public final class UtubotFilmStatesSync {
    private static final ExecutorService IO = Executors.newSingleThreadExecutor();
    private static final int MAX_ROUNDS = 20;
    private static final Object SYNC_LOCK = new Object();

    /** The server's side; the backend client in the app, a fake in tests */
    public interface Source {
        void put(Entry change) throws IOException;

        Feed states(long since) throws IOException;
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

    private UtubotFilmStatesSync() {
    }

    /**
     * One round. Blocking: call it off the main thread.
     *
     * @return true when this TV's states changed
     */
    public static boolean sync(UtubotFilmStates store, Source source) throws IOException {
        synchronized (SYNC_LOCK) {
            return round(store, source);
        }
    }

    private static boolean round(UtubotFilmStates store, Source source) throws IOException {
        for (Entry change : store.pending()) {
            try {
                source.put(change);
            } catch (IOException e) {
                if (!refusedForGood(e)) {
                    throw e;
                }
            }

            store.settle(change);
        }

        boolean changed = false;

        for (int round = 0; round < MAX_ROUNDS; round++) {
            Feed feed = source.states(store.seq());

            if (!feed.items.isEmpty()) {
                changed = true;
            }

            store.applyFeed(feed.items, feed.seq);

            if (!feed.more) {
                break;
            }
        }

        return changed;
    }

    static boolean refusedForGood(IOException error) {
        return error.getMessage() != null && error.getMessage().endsWith("HTTP 400");
    }

    /** The round for the films screens and the settings cycle; false when the server cannot be reached (the changes stay queued) */
    public static boolean runInApp(Context context) {
        UtubotSettings settings = UtubotSettings.instance(context);

        if (settings.getUrl().isEmpty()) {
            return false;
        }

        try {
            return sync(new UtubotFilmStates(context), new UtubotStremioClient(settings.getUrl(), settings.getToken()));
        } catch (IOException e) {
            return false;
        }
    }

    /** Sends the queue in the background, right after a toggle */
    public static void flushAsync(Context context) {
        Context app = context.getApplicationContext();
        IO.execute(() -> runInApp(app));
    }
}
