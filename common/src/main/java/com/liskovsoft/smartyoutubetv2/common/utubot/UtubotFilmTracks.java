package com.liskovsoft.smartyoutubetv2.common.utubot;

import androidx.annotation.Nullable;

import com.google.android.exoplayer2.Format;
import com.google.android.exoplayer2.text.SubtitleDecoderFactory;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Locale;

/**
 * The subtitle tracks a film's stream carries, read from the player's text tracks: each one's codec, language, forced and SDH flags and
 * label, the text ones kept and the picture ones the player's decoders cannot draw (VobSub) named as not supported, since the player
 * cannot show them. Pure data, so the listing and its grouping are tested without the player.
 */
public final class UtubotFilmTracks {
    public static final String SOURCE_EMBEDDED = "embedded";
    public static final String SOURCE_ADDON = "addon";
    public static final String SOURCE_REQUESTED = "requested";

    private UtubotFilmTracks() {
    }

    /** One text track of the stream as the player announced it (or one the image codecs would make unsupported) */
    public static final class Track {
        public final String id;
        public final String language;
        public final String mime;
        public final boolean forced;
        public final boolean sdh;
        public final String label;
        /** The log's word for the track: its MIME type says image or text */
        public final boolean image;
        /** Whether the player cannot draw this track: the note and the refusal are this (PGS and DVB are drawn, VobSub is not) */
        public final boolean undrawable;

        public Track(String id, @Nullable String language, @Nullable String mime, boolean forced, boolean sdh, @Nullable String label) {
            this.id = id == null ? "" : id;
            this.language = language == null ? "" : language;
            this.mime = mime == null ? "" : mime;
            this.forced = forced;
            this.sdh = sdh;
            this.label = label == null ? "" : label;
            this.image = isImage(this.mime);
            this.undrawable = isUndrawableMime(this.mime);
        }
    }

    /** One line of the Subtitles menu: its source group, its title and, when it is a remembered one, whether it is the one in use */
    public static final class Line {
        public final String source;
        public final String title;
        /** Whether the player cannot draw the track (VobSub): the line is marked unsupported and the pick is refused */
        public final boolean unsupported;
        public final String id;
        public final String language;

        Line(String source, String title, boolean unsupported, String id, String language) {
            this.source = source;
            this.title = title;
            this.unsupported = unsupported;
            this.id = id;
            this.language = language;
        }
    }

    public static boolean isImageFormat(@Nullable Format format) {
        return format != null && isImage(format.sampleMimeType);
    }

    public static boolean isImage(@Nullable String mime) {
        if (mime == null) {
            return false;
        }

        String lower = mime.toLowerCase(Locale.ROOT);

        return lower.equals("application/pgs") || lower.equals("application/x-pgs") || lower.equals("application/dvbsubs")
                || lower.equals("application/vobsub") || lower.equals("image/vobsub") || lower.contains("pgs") || lower.contains("dvb")
                || lower.contains("vobsub");
    }

    /**
     * Whether the player cannot draw this track: a picture subtitle whose format the player's own text decoders do not take (VobSub has
     * no decoder here; PGS and DVB do, and the picture cue is drawn). The check is the player's own, the one the track log prints as
     * "supported" (UTB-1835, UTB-2074's open question: a track the decoders draw is not refused). A format with no MIME type is a text
     * track, and a text track is drawn.
     */
    public static boolean isUndrawable(@Nullable Format format) {
        return format != null && isImage(format.sampleMimeType) && !SubtitleDecoderFactory.DEFAULT.supportsFormat(format);
    }

    /**
     * The same question {@link #isUndrawable(Format)} asks of a track that carries only its MIME type: the answer is asked of the
     * player's own decoders with a format that holds the type alone, so the listing cannot drift from the refusal (UTB-2266).
     */
    public static boolean isUndrawableMime(@Nullable String mime) {
        return mime != null && isUndrawable(Format.createImageSampleFormat(null, mime, null, Format.NO_VALUE, 0, null, null, null));
    }

    /** The codec name of a subtitle mime type, for the title: SRT, ASS/SSA, WebVTT, TTML, or the mime type for the rest */
    public static String codecName(@Nullable String mime) {
        String lower = mime == null ? "" : mime.toLowerCase(Locale.ROOT);

        if (lower.contains("subrip") || lower.equals("text/srt") || lower.endsWith("/srt")) {
            return "SRT";
        }

        if (lower.contains("ssa") || lower.contains("ass")) {
            return "ASS/SSA";
        }

        if (lower.contains("vtt")) {
            return "WebVTT";
        }

        if (lower.contains("ttml") || lower.contains("dfxp")) {
            return "TTML";
        }

        if (isImage(lower)) {
            return "PGS";
        }

        return lower.isEmpty() ? "" : mime;
    }

    /**
     * The lines of the embedded group in the order the viewer reads them: the viewer's language first, then English, then the rest;
     * each with its language name, flags and codec. A track the player cannot draw (VobSub) is one line marked unsupported; a picture
     * track its decoders draw (PGS) is a line like any other.
     */
    public static List<Line> embeddedLines(List<Track> tracks, @Nullable String viewerLanguage) {
        List<Track> sorted = new ArrayList<>(tracks);
        String viewer = UtubotSubtitlePicker.normalize(viewerLanguage);
        Collections.sort(sorted, (a, b) -> Integer.compare(rank(a.language, viewer), rank(b.language, viewer)));
        List<Line> lines = new ArrayList<>();

        for (Track track : sorted) {
            String language = UtubotSubtitlePicker.languageName(track.language);
            String name = language.isEmpty() ? "Unknown language" : language;
            StringBuilder title = new StringBuilder(name);

            if (track.forced) {
                title.append(" (forced)");
            }

            if (track.sdh) {
                title.append(" (SDH)");
            }

            if (track.undrawable) {
                title.append(": image subtitles (not supported)");
            } else {
                String codec = codecName(track.mime);

                if (!codec.isEmpty()) {
                    title.append(" - ").append(codec);
                }
            }

            lines.add(new Line(SOURCE_EMBEDDED, title.toString(), track.undrawable, track.id, track.language));
        }

        return lines;
    }

    private static int rank(String language, String viewer) {
        String lang = UtubotSubtitlePicker.normalize(language);

        if (!viewer.isEmpty() && lang.equals(viewer)) {
            return 0;
        }

        return lang.equals("en") ? 1 : 2;
    }

    /**
     * The one embedded track to use for a remembered language: the first track the player can draw in that language (a forced track is
     * not picked over a full one), or null when the file has none.
     */
    @Nullable
    public static Track rememberedTrack(List<Track> tracks, @Nullable String language) {
        String wanted = UtubotSubtitlePicker.normalize(language);

        if (wanted.isEmpty()) {
            return null;
        }

        Track forced = null;

        for (Track track : tracks) {
            if (track.undrawable || !UtubotSubtitlePicker.normalize(track.language).equals(wanted)) {
                continue;
            }

            if (!track.forced) {
                return track;
            }

            if (forced == null) {
                forced = track;
            }
        }

        return forced;
    }

    /** The lines of the group as a compact summary for the debug log: "embedded 3, unsupported 1" */
    public static String summary(List<Track> tracks) {
        int image = 0;

        for (Track track : tracks) {
            if (track.image) {
                image++;
            }
        }

        return "text " + (tracks.size() - image) + ", image " + image;
    }
}
