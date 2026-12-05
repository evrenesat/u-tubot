package com.liskovsoft.smartyoutubetv2.common.utubot;

import androidx.annotation.Nullable;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotRealDebridClient.Stream;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotStreamChoice.Signature;

import org.json.JSONException;
import org.json.JSONObject;

/**
 * The stream a viewer uses for a series, per series id (the IMDb id of the {@code imdb:<tt>:<S>:<E>} source key). Stored on this TV in the
 * settings ({@link UtubotSettings#getFilmsStreamPrefs}) and mirrored to the server (`PUT /v1/films/stream-prefs/{series}`), so it survives a
 * reinstall and every TV of the user follows it. A manual choice replaces the stored signature; "Forget" removes it.
 */
public final class UtubotStreamPrefs {
    private UtubotStreamPrefs() {
    }

    /** The stored signature of a series, or null when none is kept (or the stored text is not readable) */
    @Nullable
    public static Signature get(UtubotSettings settings, String seriesId) {
        try {
            return Signature.fromJson(new JSONObject(settings.getFilmsStreamPrefs()).optJSONObject(seriesId));
        } catch (JSONException e) {
            return null;
        }
    }

    /** Stores the signature of a series; {@code null} forgets it */
    public static void put(UtubotSettings settings, String seriesId, @Nullable Signature signature) {
        try {
            JSONObject all = new JSONObject(settings.getFilmsStreamPrefs());

            if (signature == null) {
                all.remove(seriesId);
            } else {
                all.put(seriesId, signature.toJson());
            }

            settings.setFilmsStreamPrefs(all.toString());
        } catch (JSONException e) {
            settings.setFilmsStreamPrefs("{}");
        }
    }

    /** The series id of a source key {@code imdb:<tt>:<S>:<E>} (or a bare {@code tt...} id); empty when the key is not one */
    public static String seriesOf(String sourceKey) {
        String text = sourceKey == null ? "" : sourceKey.trim();

        if (text.startsWith("imdb:")) {
            text = text.substring("imdb:".length());
        }

        int colon = text.indexOf(':');

        return colon < 0 ? text : text.substring(0, colon);
    }

    /**
     * The order of the candidates for the next episode of a series: the stored signature's match first (when there is one), then the rest in
     * {@link UtubotStreamChoice#ranked} order.
     */
    public static java.util.List<Stream> candidates(java.util.List<Stream> ranked, @Nullable Signature stored, String addon) {
        java.util.List<Stream> order = new java.util.ArrayList<>(ranked);

        if (stored == null) {
            return order;
        }

        Stream match = UtubotStreamChoice.matchSignature(ranked, stored, addon);

        if (match != null) {
            order.remove(match);
            order.add(0, match);
        }

        return order;
    }

    /** The cached stream of {@code streams} that matches the stored signature, or null when none is stored or none is available */
    @Nullable
    public static Stream remembered(java.util.List<Stream> streams, @Nullable Signature stored) {
        return stored == null ? null : UtubotStreamChoice.matchSignature(streams, stored, stored.addon);
    }

    /** The stream the details path plays: the remembered one when it is available, else the first cached of {@code ranked}, else null */
    @Nullable
    public static Stream preferred(java.util.List<Stream> ranked, @Nullable Signature stored) {
        Stream remembered = remembered(ranked, stored);

        if (remembered != null) {
            return remembered;
        }

        for (Stream stream : ranked) {
            if (!stream.isUncached()) {
                return stream;
            }
        }

        return null;
    }

    /**
     * Whether a stream that played for {@code playedS} seconds without an error is kept as the series' stream: only after
     * {@link UtubotStreamChoice#STICKY_AFTER_S}, so a stream that failed at once is never kept.
     */
    public static boolean keepAfterPlay(long playedS, boolean errored) {
        return !errored && playedS >= UtubotStreamChoice.STICKY_AFTER_S;
    }

    /**
     * The next candidate after one that did not start: the first of the rest that is not the failed one, or null when none is left. A failed
     * stream is never tried again for the same play.
     */
    @Nullable
    public static Stream fallback(java.util.List<Stream> order, Stream failed) {
        for (Stream stream : order) {
            if (stream != failed && !stream.isUncached()) {
                return stream;
            }
        }

        return null;
    }
}
