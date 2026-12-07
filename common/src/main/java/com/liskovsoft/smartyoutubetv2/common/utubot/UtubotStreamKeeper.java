package com.liskovsoft.smartyoutubetv2.common.utubot;

import androidx.annotation.Nullable;

import java.util.Locale;

/**
 * Tracks the playing time of a series episode: after {@link UtubotStreamChoice#STICKY_AFTER_S} without an error the play counts as started.
 * Only a stream a viewer picked by hand is kept for the series ({@link UtubotStreamPrefs}); an automatic pick is never stored.
 *
 * <p>The addon id is the host of the addon address only: the address can carry a Real-Debrid key in its path, which is never stored.
 */
public final class UtubotStreamKeeper {
    private final String mReleaseKey;
    private long mPlayedMs;
    private boolean mErrored;
    private boolean mKept;

    private UtubotStreamKeeper(String releaseKey) {
        mReleaseKey = releaseKey;
    }

    /** A keeper for the series episode played from this release; null for a film (films have no series to keep for) */
    @Nullable
    public static UtubotStreamKeeper forFilm(@Nullable UtubotFilmPlay film) {
        if (film == null || !film.isSeries()) {
            return null;
        }

        return new UtubotStreamKeeper(film.releaseKey());
    }

    /** Whether this keeper belongs to the release the film plays */
    public boolean isFor(UtubotFilmPlay film) {
        return mReleaseKey.equals(film.releaseKey());
    }

    /** Playing time reported by the player (ms); keeps the stream once the threshold is reached with no error */
    public void onPlayed(long deltaMs) {
        if (mKept || mErrored || deltaMs <= 0) {
            return;
        }

        mPlayedMs += deltaMs;

        if (UtubotStreamPrefs.keepAfterPlay(mPlayedMs / 1000, mErrored)) {
            mKept = true;
        }
    }

    /** A player error: this play does not keep its stream */
    public void onError() {
        mErrored = true;
    }

    public boolean isKept() {
        return mKept;
    }

    /** The host of an addon address, lower case; never the path or a key. Empty when the address is not one */
    public static String addonId(@Nullable String addonUrl) {
        String text = addonUrl == null ? "" : addonUrl.trim();
        int scheme = text.indexOf("://");

        if (scheme >= 0) {
            text = text.substring(scheme + 3);
        }

        int end = text.length();

        for (char c : new char[] {'/', '?', '#', '@'}) {
            int at = text.indexOf(c);

            if (at >= 0 && at < end) {
                end = at;
            }
        }

        int colon = text.indexOf(':');

        if (colon >= 0 && colon < end) {
            end = colon;
        }

        return text.substring(0, end).toLowerCase(Locale.US);
    }
}
