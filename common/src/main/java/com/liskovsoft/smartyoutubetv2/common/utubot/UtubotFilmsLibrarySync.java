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
        if (nowMs - mWatchlist.syncedAtMs() < minAgeMs) {
            return false;
        }

        try {
            UtubotStremioClient.ImportResult result = mSource.library();

            if (!result.connected) {
                return false;
            }

            mWatchlist.apply(result);

            return true;
        } catch (IOException e) {
            // A server that cannot be reached keeps the last copy; the next round tries again
            return false;
        }
    }

    /** The sync for the films screens and the settings cycle: nothing unless the films entry is on */
    public static boolean runInApp(Context context, long minAgeMs) {
        UtubotSettings settings = UtubotSettings.instance(context);

        if (!settings.isFilmsDeveloperEnabled() || settings.getUrl().isEmpty()) {
            return false;
        }

        UtubotStremioClient client = new UtubotStremioClient(settings.getUrl(), settings.getToken());

        return new UtubotFilmsLibrarySync(new UtubotFilmsWatchlist(context), client::library)
                .syncIfOlderThan(minAgeMs, System.currentTimeMillis());
    }
}
