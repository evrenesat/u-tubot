package com.liskovsoft.smartyoutubetv2.common.utubot;

import androidx.annotation.Nullable;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotRealDebridClient.Stream;

import java.util.List;

/**
 * The one rule for which stream of a film's list the viewer gets: Play and the Cuts button of the details page both ask it, so a cut is
 * built for the stream that then plays. The viewer's choice (a stream picked in the list or in the Cuts question) wins; without one it is
 * the best stream. Real-Debrid answers a file it is still downloading with a placeholder video: such a stream is passed over for the next one,
 * and an uncached one is never taken by itself.
 */
public final class UtubotFilmStreamPick {
    private UtubotFilmStreamPick() {
    }

    /** The stream that plays, or null when none of the cached streams is playable */
    @Nullable
    public static Stream resolve(List<Stream> streams, @Nullable Stream chosen, UtubotRealDebridClient.PlaceholderCheck isPlaceholder,
                                 @Nullable Runnable skipped) {
        int from = chosen == null ? 0 : Math.max(0, streams.indexOf(chosen));

        return UtubotRealDebridClient.firstPlayable(streams, from, isPlaceholder, skipped);
    }

    /** The first cached stream, what Play offers before the viewer chose; null when none is cached */
    @Nullable
    public static Stream best(List<Stream> streams) {
        for (Stream stream : streams) {
            if (!stream.isUncached()) {
                return stream;
            }
        }

        return null;
    }

    /** The stream of a list that is the release a cut was made for (same file name and size); an uncached entry is not offered */
    @Nullable
    public static Stream release(List<Stream> streams, String releaseKey) {
        for (Stream stream : streams) {
            if (!stream.isUncached() && UtubotFilmPlay.normalizeReleaseKey(releaseKey).equals(releaseKeyOf(stream))) {
                return stream;
            }
        }

        return null;
    }

    public static String releaseKeyOf(Stream stream) {
        return UtubotFilmPlay.normalizeReleaseKey(stream.sizeBytes > 0 ? stream.name + "|" + stream.sizeBytes : stream.name);
    }
}
