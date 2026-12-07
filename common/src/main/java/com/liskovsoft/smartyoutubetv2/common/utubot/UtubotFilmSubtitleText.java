package com.liskovsoft.smartyoutubetv2.common.utubot;

import androidx.annotation.Nullable;

import com.google.android.exoplayer2.text.Cue;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

/**
 * The case of the subtitle track the player plays, as the screen shows it and as the film captions keep it. The track is set when a
 * subtitle is selected (its language and the viewer's switch); each consumer holds its own reader of that track, so the cues of one
 * track share one majority window per consumer. A reader is made again when the track changes.
 */
public final class UtubotFilmSubtitleText {
    private static volatile Track sTrack = Track.OFF;

    private UtubotFilmSubtitleText() {
    }

    /** The track now selected: its language sets the case rules; off when the viewer's switch is off or the track is not text */
    public static void selectTrack(boolean enabled, @Nullable String lang) {
        sTrack = enabled ? new Track(lang) : Track.OFF;
    }

    /** A reader of the selected track: one per consumer, made again when the track changes */
    public static Reader reader() {
        return new Reader(sTrack);
    }

    /** The reader a consumer keeps: the same one while the track is the same, a new one after {@link #selectTrack} */
    public static Reader reader(@Nullable Reader current) {
        Track track = sTrack;

        return current != null && current.track == track ? current : new Reader(track);
    }

    /** The case of one track: its language and its switch; the off track changes nothing */
    static final class Track {
        static final Track OFF = new Track(null, false);
        final String lang;
        final boolean on;

        Track(@Nullable String lang) {
            this(lang, true);
        }

        private Track(@Nullable String lang, boolean on) {
            this.lang = lang;
            this.on = on;
        }
    }

    /** The case of the cues of one consumer, in the order they come */
    public static final class Reader {
        private final Track track;
        @Nullable
        private final UtubotSubtitleCase.Track mCase;

        Reader(Track track) {
            this.track = track;
            this.mCase = track.on ? new UtubotSubtitleCase.Track(track.lang, Collections.<String, String>emptyMap()) : null;
        }

        public List<Cue> cues(@Nullable List<Cue> cues) {
            if (cues == null || mCase == null) {
                return cues;
            }

            List<Cue> out = new ArrayList<>(cues.size());

            for (Cue cue : cues) {
                out.add(cue.text == null ? cue : new Cue(mCase.apply(cue.text.toString())));
            }

            return out;
        }

        public String text(@Nullable String text) {
            if (text == null) {
                return "";
            }

            return mCase == null ? text : mCase.apply(text);
        }
    }
}
