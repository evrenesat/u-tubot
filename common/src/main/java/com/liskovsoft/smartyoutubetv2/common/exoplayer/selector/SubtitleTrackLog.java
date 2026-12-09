package com.liskovsoft.smartyoutubetv2.common.exoplayer.selector;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;

import com.google.android.exoplayer2.C;
import com.google.android.exoplayer2.Format;
import com.google.android.exoplayer2.source.TrackGroup;
import com.google.android.exoplayer2.source.TrackGroupArray;
import com.google.android.exoplayer2.text.SubtitleDecoderFactory;
import com.google.android.exoplayer2.trackselection.TrackSelection;
import com.google.android.exoplayer2.trackselection.TrackSelectionArray;
import com.google.android.exoplayer2.util.MimeTypes;
import com.liskovsoft.sharedutils.mylogger.Log;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotPlayerLog;

import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

/**
 * What the player exposes for a film's subtitles: one line per text track (group and track index, language, label, sample MIME type,
 * whether the renderer can draw it, whether it is selected), and one line saying when there are no text tracks at all, with the types
 * the stream does carry. Read from the player's own groups, so a track missing from the picker is visible in the log.
 */
public final class SubtitleTrackLog {
    public static final String LOG_TAG = "UtubotFilmSubs";
    public static final String LOG_EVENT = "player.subtitle.track";
    public static final String LOG_EVENT_NONE = "player.subtitle.none";
    private static final String SEPARATOR = " ";

    private SubtitleTrackLog() {
    }

    /** Every text track of the stream goes to the player log, one event each; a stream without any is one event naming its types */
    public static void logTracks(@Nullable TrackGroupArray groups, @Nullable TrackSelectionArray selections) {
        if (groups == null) {
            return;
        }

        Set<Format> selected = new HashSet<>();

        if (selections != null) {
            for (TrackSelection selection : selections.getAll()) {
                for (int i = 0; selection != null && i < selection.length(); i++) {
                    selected.add(selection.getFormat(i));
                }
            }
        }

        List<String> lines = describeAll(groups, selected);

        if (lines.isEmpty()) {
            String types = "no text tracks: " + describeTypes(groups);
            Log.d(LOG_TAG, types);
            event(LOG_EVENT_NONE, types);
            return;
        }

        for (String line : lines) {
            Log.d(LOG_TAG, line);
            event(LOG_EVENT, line);
        }
    }

    private static void event(String name, String detail) {
        if (UtubotPlayerLog.isEnabled()) {
            UtubotPlayerLog.event(name, detail);
        }
    }

    /** One line per text track of the groups: "g=0 t=2 lang=eng label=... mime=... supported=yes selected=no" */
    @NonNull
    public static List<String> describeAll(@NonNull TrackGroupArray groups, @NonNull Set<Format> selected) {
        List<String> lines = new ArrayList<>();

        for (int g = 0; g < groups.length; g++) {
            TrackGroup group = groups.get(g);

            for (int t = 0; t < group.length; t++) {
                Format format = group.getFormat(t);

                if (isTextTrack(format)) {
                    lines.add(describe(g, t, format, selected.contains(format), supported(format)));
                }
            }
        }

        return lines;
    }

    /** The whole stream: the count of groups and the type and sample MIME type of each track, so an absent text track is visible */
    @NonNull
    public static String describeTypes(@NonNull TrackGroupArray groups) {
        List<String> parts = new ArrayList<>();

        for (int g = 0; g < groups.length; g++) {
            TrackGroup group = groups.get(g);

            for (int t = 0; t < group.length; t++) {
                Format format = group.getFormat(t);
                parts.add(typeOf(format.sampleMimeType) + ":" + (format.sampleMimeType != null ? format.sampleMimeType : "none"));
            }
        }

        return groups.length + " groups, formats: " + (parts.isEmpty() ? "none" : String.join(", ", parts));
    }

    /** A subtitle track of the file, text or image: the classes of the player (SRT and ASS are application/ and text/ types) */
    public static boolean isTextTrack(@NonNull Format format) {
        return MimeTypes.getTrackType(format.sampleMimeType) == C.TRACK_TYPE_TEXT;
    }

    /** Whether the player's text decoders draw the track (SRT, ASS, WebVTT, TTML, PGS, DVB...): the same check the text renderer makes */
    public static boolean supported(@NonNull Format format) {
        return SubtitleDecoderFactory.DEFAULT.supportsFormat(format);
    }

    static String describe(int group, int track, @NonNull Format format, boolean selected, boolean supported) {
        return "g=" + group + SEPARATOR + "t=" + track + SEPARATOR
                + "lang=" + (format.language != null ? format.language : "none") + SEPARATOR
                + "label=" + (format.label != null ? format.label : "none") + SEPARATOR
                + "mime=" + format.sampleMimeType + SEPARATOR
                + "supported=" + (supported ? "yes" : "no") + SEPARATOR
                + "selected=" + (selected ? "yes" : "no");
    }

    private static String typeOf(@Nullable String mime) {
        if (MimeTypes.isVideo(mime)) {
            return "video";
        }

        if (MimeTypes.isAudio(mime)) {
            return "audio";
        }

        if (MimeTypes.getTrackType(mime) == C.TRACK_TYPE_TEXT) {
            return "text";
        }

        return "other";
    }
}
