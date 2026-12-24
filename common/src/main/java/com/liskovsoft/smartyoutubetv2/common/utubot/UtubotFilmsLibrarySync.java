package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;

import java.io.IOException;

/**
 * Takes the owner's Stremio library from the u·tubot server into this TV's films store, with no button:
 * when the films home opens and on the settings-sync cycle. The server keeps the library (read from Stremio
 * after each web import and once a day); this only copies it, so a round is one small request.
 */
public final class UtubotFilmsLibrarySync {
    /** On the settings-sync cycle a copy younger than this is not asked for again */
    public static final long CYCLE_MIN_AGE_MS = 15 * 60_000L;
    /** When the films home opens a copy younger than this is not asked for again */
    public static final long OPEN_MIN_AGE_MS = 60_000L;

    /** Where the library comes from; the client in the app, a fake in tests */
    public interface Source {
        UtubotStremioClient.ImportResult library() throws IOException;
    }

    /** What a round did: the store changed, nothing was due or connected, or it failed with a plain one-line notice */
    public static final class Outcome {
        public static final Outcome UNCHANGED = new Outcome(false, "");
        public static final Outcome CHANGED = new Outcome(true, "");

        public final boolean changed;
        /** Empty unless the round failed; plain words for the screen, never the backend address */
        public final String notice;

        private Outcome(boolean changed, String notice) {
            this.changed = changed;
            this.notice = notice;
        }

        static Outcome failed(String notice) {
            return new Outcome(false, notice);
        }

        public boolean isFailed() {
            return !notice.isEmpty();
        }
    }

    private final UtubotFilmsWatchlist mWatchlist;
    private final Source mSource;

    public UtubotFilmsLibrarySync(UtubotFilmsWatchlist watchlist, Source source) {
        mWatchlist = watchlist;
        mSource = source;
    }

    /**
     * Copies the library when the copy on this TV is older than {@code minAgeMs}. Blocking: call it off the main thread.
     *
     * @return true when the store changed
     */
    public boolean syncIfOlderThan(long minAgeMs, long nowMs) {
        return syncOutcome(minAgeMs, nowMs).changed;
    }

    /** Like {@link #syncIfOlderThan}, and says why when the round failed. The last copy stays; the next round tries again. */
    public Outcome syncOutcome(long minAgeMs, long nowMs) {
        if (nowMs - mWatchlist.syncedAtMs() < minAgeMs) {
            return Outcome.UNCHANGED;
        }

        try {
            UtubotStremioClient.ImportResult result = mSource.library();

            if (!result.connected) {
                return Outcome.UNCHANGED;
            }

            mWatchlist.apply(result);

            return Outcome.CHANGED;
        } catch (IOException e) {
            return Outcome.failed(notice(e));
        }
    }

    /** One plain line for a failed round: what to do, not the status code or the address */
    static String notice(IOException error) {
        String message = error.getMessage() != null ? error.getMessage() : "";

        if (message.endsWith("HTTP 401") || message.endsWith("HTTP 403")) {
            return "Stremio could not sync: this TV is not signed in to your u\u00b7tubot server. Pair it again in Settings.";
        }

        if (message.contains("could not be reached")) {
            return "Stremio could not sync: the u\u00b7tubot server cannot be reached. It will try again.";
        }

        return "Stremio could not sync right now. It will try again.";
    }

    /** The sync for the films screens and the settings cycle: nothing unless the films entry is on */
    public static boolean runInApp(Context context, long minAgeMs) {
        return outcomeInApp(context, minAgeMs).changed;
    }

    /** {@link #runInApp} with the reason of a failure, for the screen's one-line notice */
    public static Outcome outcomeInApp(Context context, long minAgeMs) {
        UtubotSettings settings = UtubotSettings.instance(context);

        if (!settings.isFilmsDeveloperEnabled() || settings.getUrl().isEmpty()) {
            return Outcome.UNCHANGED;
        }

        UtubotStremioClient client = new UtubotStremioClient(settings.getUrl(), settings.getToken());

        Outcome outcome = new UtubotFilmsLibrarySync(new UtubotFilmsWatchlist(context), client::library)
                .syncOutcome(minAgeMs, System.currentTimeMillis());

        // The film states (Want to watch, Watched, Liked, Disliked) follow the server on every round: queued changes go out, its changes come in
        boolean statesChanged = UtubotFilmStatesSync.runInApp(context);

        // The watch progress follows right after the states, at most every 5 minutes unless the round is asked for at once
        boolean progressChanged = UtubotFilmProgressSync.runInApp(context, Math.min(minAgeMs, UtubotFilmProgressSync.PULL_MIN_AGE_MS));

        // The server's Continue watching list follows the progress round: one fetch with the stored ETag, kept as this TV's copy
        boolean continueChanged = UtubotFilmsContinue.refreshInApp(context);

        return (statesChanged || progressChanged || continueChanged) && !outcome.changed && !outcome.isFailed() ? Outcome.CHANGED : outcome;
    }
}
