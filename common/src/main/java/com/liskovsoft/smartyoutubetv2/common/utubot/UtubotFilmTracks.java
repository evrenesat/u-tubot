package com.liskovsoft.smartyoutubetv2.common.utubot;

import androidx.annotation.Nullable;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Locale;

/**
 * The subtitle tracks a film's stream carries, read from the player's text tracks: each one's codec, language, forced and SDH flags and
 * label, the text ones kept and the image ones (PGS, VobSub) named as not supported, since the player cannot draw them. Pure data, so the
 * listing and its grouping are tested without the player.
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
        public final boolean image;

        public Track(String id, @Nullable String language, @Nullable String mime, boolean forced, boolean sdh, @Nullable String label) {
            this.id = id == null ? "" : id;
            this.language = language == null ? "" : language;
            this.mime = mime == null ? "" : mime;
            this.forced = forced;
            this.sdh = sdh;
            this.label = label == null ? "" : label;
            this.image = isImage(this.mime);
        }
    }

    /** One line of the Subtitles menu: its source group, its title and, when it is a remembered one, whether it is the one in use */
    public static final class Line {
        public final String source;
        public final String title;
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

    /** The note on an image track in a menu: the player cannot draw it */
    public static final String IMAGE_NOTE = "image subtitles (not supported)";

    public static boolean isImage(@Nullable String mime) {
        if (mime == null) {
            return false;
        }

        String lower = mime.toLowerCase(Locale.ROOT);

        return lower.equals("application/pgs") || lower.equals("application/x-pgs") || lower.equals("application/dvbsubs")
                || lower.equals("application/vobsub") || lower.equals("image/vobsub") || lower.contains("pgs") || lower.contains("dvb")
                || lower.contains("vobsub");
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
     * The lines of the embedded group in the order the viewer reads them: the text tracks, the viewer's language first, then English, then
     * the rest, and within a language the full tracks before the forced ones; each with its language name, flags and codec. An image track
     * is one line marked unsupported.
     */
    public static List<Line> embeddedLines(List<Track> tracks, @Nullable String viewerLanguage) {
        List<Track> sorted = new ArrayList<>(tracks);
        String viewer = UtubotSubtitlePicker.normalize(viewerLanguage);
        Collections.sort(sorted, (a, b) -> {
            int byLanguage = Integer.compare(rank(a.language, viewer), rank(b.language, viewer));

            return byLanguage != 0 ? byLanguage : Boolean.compare(a.forced, b.forced);
        });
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

            if (track.image) {
                title.append(": ").append(IMAGE_NOTE);
            } else {
                String codec = codecName(track.mime);

                if (!codec.isEmpty()) {
                    title.append(" - ").append(codec);
                }
            }

            lines.add(new Line(SOURCE_EMBEDDED, title.toString(), track.image, track.id, track.language));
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
     * The one embedded track to use for a remembered language: a text track that is neither forced nor SDH first, then an SDH one, then a
     * forced one (only when the file has no other track in that language). An image track is never picked; null when the file has none.
     */
    @Nullable
    public static Track rememberedTrack(List<Track> tracks, @Nullable String language) {
        String wanted = UtubotSubtitlePicker.normalize(language);

        if (wanted.isEmpty()) {
            return null;
        }

        Track sdh = null;
        Track forced = null;

        for (Track track : tracks) {
            if (track.image || !UtubotSubtitlePicker.normalize(track.language).equals(wanted)) {
                continue;
            }

            if (track.forced) {
                if (forced == null) {
                    forced = track;
                }
            } else if (track.sdh) {
                if (sdh == null) {
                    sdh = track;
                }
            } else {
                return track;
            }
        }

        return sdh != null ? sdh : forced;
    }

    /**
     * The track a late check picks: the viewer's stored track when the file has it now, else the remembered language's track. Null when
     * neither is there (nothing is changed then).
     */
    @Nullable
    public static Track lateTrack(List<Track> tracks, @Nullable String storedId, @Nullable String language) {
        for (Track track : tracks) {
            if (storedId != null && storedId.equals(track.id)) {
                return track;
            }
        }

        return rememberedTrack(tracks, language);
    }

    /** The embedded tracks as a compact summary for the debug log: "embedded 3, unsupported 1" (the image ones are the unsupported) */
    public static String summary(List<Track> tracks) {
        int image = 0;

        for (Track track : tracks) {
            if (track.image) {
                image++;
            }
        }

        return "embedded " + tracks.size() + ", unsupported " + image;
    }
}
