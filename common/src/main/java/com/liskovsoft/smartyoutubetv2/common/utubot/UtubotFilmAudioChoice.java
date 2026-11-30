package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;
import android.content.SharedPreferences;

import androidx.annotation.Nullable;

import com.google.android.exoplayer2.Format;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.selector.AudioTrackRoles;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.selector.FormatItem;

import java.util.List;
import java.util.Objects;

/**
 * The audio track the viewer picked for a film or an episode, remembered per title on this TV. A track is told apart by what the file
 * says about it (title, language, channels, codec), not by its number: the next stream of the same title may order its tracks
 * differently.
 */
public final class UtubotFilmAudioChoice {
    static final String PREFS = "utubot_film_audio";
    private static final String FIELD_SEPARATOR = "\u001f";
    private static final int FIELDS = 5;
    private static final int SCORE_NONE = 0;
    private static final int SCORE_ROLE = 1;
    private static final int SCORE_SAME_LANGUAGE_CHANNELS = 2;
    private static final int SCORE_EXACT = 3;

    public final String title;
    public final String language;
    public final int channels;
    public final String mime;
    public final AudioTrackRoles.Role role;

    UtubotFilmAudioChoice(String title, String language, int channels, String mime, AudioTrackRoles.Role role) {
        this.title = title;
        this.language = language;
        this.channels = channels;
        this.mime = mime;
        this.role = role;
    }

    public static UtubotFilmAudioChoice of(Format format) {
        return new UtubotFilmAudioChoice(nonNull(format.label), nonNull(format.language), format.channelCount, nonNull(format.sampleMimeType),
                AudioTrackRoles.roleOf(format));
    }

    /** A film's audio track picked in the player: kept for that title. Anything but a film's own track is ignored. */
    public static void remember(Context context, @Nullable Video video, FormatItem formatItem) {
        if (video == null || video.film == null || formatItem.getTrack() == null || formatItem.getTrack().format == null) {
            return;
        }

        new Store(context).set(video.film.progressId, of(formatItem.getTrack().format));
    }

    @Nullable
    static UtubotFilmAudioChoice decode(@Nullable String text) {
        if (text == null) {
            return null;
        }

        String[] fields = text.split(FIELD_SEPARATOR, -1);

        if (fields.length != FIELDS) {
            return null;
        }

        try {
            return new UtubotFilmAudioChoice(fields[0], fields[1], Integer.parseInt(fields[2]), fields[3], AudioTrackRoles.Role.valueOf(fields[4]));
        } catch (IllegalArgumentException e) {
            return null;
        }
    }

    String encode() {
        return title + FIELD_SEPARATOR + language + FIELD_SEPARATOR + channels + FIELD_SEPARATOR + mime + FIELD_SEPARATOR + role.name();
    }

    /**
     * The index of the track that is the remembered one, or -1. The same title, language, channels and codec is the track; failing
     * that, the same language, channels and kind (another release names its tracks differently); a track of another kind is never it.
     */
    public int indexIn(List<Format> formats) {
        int best = -1;
        int bestScore = SCORE_NONE;

        for (int i = 0; i < formats.size(); i++) {
            int score = score(formats.get(i));

            if (score > bestScore) {
                best = i;
                bestScore = score;
            }
        }

        return best;
    }

    private int score(Format format) {
        UtubotFilmAudioChoice other = of(format);

        if (other.role != role || !other.mime.equals(mime)) {
            return SCORE_NONE;
        }

        boolean sameLanguageChannels = other.language.equals(language) && other.channels == channels;

        if (sameLanguageChannels && other.title.equals(title)) {
            return SCORE_EXACT;
        }

        return sameLanguageChannels ? SCORE_SAME_LANGUAGE_CHANNELS : SCORE_ROLE;
    }

    private static String nonNull(@Nullable String text) {
        return text == null ? "" : text;
    }

    @Override
    public boolean equals(Object o) {
        return o instanceof UtubotFilmAudioChoice && encode().equals(((UtubotFilmAudioChoice) o).encode());
    }

    @Override
    public int hashCode() {
        return Objects.hash(encode());
    }

    /** The choice per title */
    public static final class Store {
        private final SharedPreferences mPrefs;

        public Store(Context context) {
            mPrefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        }

        @Nullable
        public UtubotFilmAudioChoice get(String titleKey) {
            return decode(mPrefs.getString(titleKey, null));
        }

        public void set(String titleKey, UtubotFilmAudioChoice choice) {
            mPrefs.edit().putString(titleKey, choice.encode()).apply();
        }
    }
}
