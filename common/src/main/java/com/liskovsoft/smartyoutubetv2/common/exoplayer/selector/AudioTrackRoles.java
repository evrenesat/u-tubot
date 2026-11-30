package com.liskovsoft.smartyoutubetv2.common.exoplayer.selector;

import android.text.TextUtils;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;

import com.google.android.exoplayer2.C;
import com.google.android.exoplayer2.Format;
import com.google.android.exoplayer2.RendererCapabilities;
import com.google.android.exoplayer2.source.TrackGroup;
import com.google.android.exoplayer2.source.TrackGroupArray;
import com.google.android.exoplayer2.trackselection.TrackSelection;
import com.google.android.exoplayer2.trackselection.TrackSelectionArray;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotPlayerLog;

import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.regex.Pattern;

/**
 * What an audio track of a film file is for: the programme, a commentary (director, cast, interview, narration) or an audio description.
 * <p>
 * ExoPlayer's own ranking puts a track with the "default" flag before the number of channels, and a track the TV can decode before
 * every other. A film file that flags its commentary as default, or whose 5.1 main track the TV cannot decode, therefore starts with the
 * commentary. The default pick here never takes a commentary or a description while a programme track is playable.
 * <p>
 * Signals, strongest first: the role flags the Matroska reader sets from FlagCommentary, FlagVisualImpaired and FlagTextDescriptions,
 * then the track title.
 */
public final class AudioTrackRoles {
    public enum Role { MAIN, COMMENTARY, DESCRIPTION }

    private static final Pattern COMMENTARY_TITLE = Pattern.compile(
            "(?iu)comment|kommentar|commentaire|comentari|commento|commentaar|director(?!.{0,3}s? cut)|narrat|interview|isolated|"
                    + "\\bcast\\b|\\bcrew\\b");
    private static final Pattern DESCRIPTION_TITLE = Pattern.compile(
            "(?iu)audio[ ._-]?descri|descriptive|described|audiodescri|audiobeschreib|beschreibung|(?<![\\p{L}\\p{N}])ad(?![\\p{L}\\p{N}])|"
                    + "visually[ ._-]?impaired");
    public static final String LOG_EVENT = "player.audio.track";
    private static final String SEPARATOR = " ";

    private static String sCommentaryMark = "Commentary";
    private static String sDescriptionMark = "Description";

    private AudioTrackRoles() {
    }

    /** The chips of the audio picker come from the string resources */
    public static void setMarks(@Nullable String commentary, @Nullable String description) {
        sCommentaryMark = TextUtils.isEmpty(commentary) ? sCommentaryMark : commentary;
        sDescriptionMark = TextUtils.isEmpty(description) ? sDescriptionMark : description;
    }

    @NonNull
    public static Role roleOf(@Nullable Format format) {
        if (format == null) {
            return Role.MAIN;
        }

        if ((format.roleFlags & C.ROLE_FLAG_COMMENTARY) != 0) {
            return Role.COMMENTARY;
        }

        if ((format.roleFlags & C.ROLE_FLAG_DESCRIBES_VIDEO) != 0) {
            return Role.DESCRIPTION;
        }

        String title = format.label;

        if (TextUtils.isEmpty(title)) {
            return Role.MAIN;
        }

        if (DESCRIPTION_TITLE.matcher(title).find()) {
            return Role.DESCRIPTION;
        }

        return COMMENTARY_TITLE.matcher(title).find() ? Role.COMMENTARY : Role.MAIN;
    }

    public static boolean isMain(@Nullable Format format) {
        return roleOf(format) == Role.MAIN;
    }

    /** The chip of the picker: empty for the programme track, and when the title already says it */
    @NonNull
    public static String roleMark(@Nullable Format format) {
        Role role = roleOf(format);

        if (role == Role.MAIN) {
            return "";
        }

        String mark = role == Role.COMMENTARY ? sCommentaryMark : sDescriptionMark;
        String title = format != null ? format.label : null;

        return title != null && title.toLowerCase(Locale.ROOT).contains(mark.toLowerCase(Locale.ROOT)) ? "" : mark;
    }

    /**
     * The support matrix of the renderer with every commentary and description track marked as not playable, so the default pick
     * leaves them out. Null when there is nothing to leave out: no such track, or no programme track left to play.
     */
    @Nullable
    public static int[][] mainOnlySupports(TrackGroupArray groups, int[][] formatSupports) {
        int[][] result = new int[formatSupports.length][];
        boolean hasOther = false;
        boolean hasMain = false;

        for (int g = 0; g < groups.length && g < formatSupports.length; g++) {
            TrackGroup group = groups.get(g);
            result[g] = formatSupports[g].clone();

            for (int t = 0; t < group.length && t < result[g].length; t++) {
                if (!isMain(group.getFormat(t))) {
                    result[g][t] = RendererCapabilities.FORMAT_UNSUPPORTED_TYPE;
                    hasOther = hasOther || isHandled(formatSupports[g][t]);
                } else if (isHandled(formatSupports[g][t])) {
                    hasMain = true;
                }
            }
        }

        return hasOther && hasMain ? result : null;
    }

    private static boolean isHandled(int formatSupport) {
        return (formatSupport & RendererCapabilities.FORMAT_SUPPORT_MASK) == RendererCapabilities.FORMAT_HANDLED;
    }

    /** How a track is told apart in the player log: id, title, language, channels, codec, flags and whether it plays */
    @NonNull
    public static String describe(Format format, boolean selected) {
        List<String> flags = new ArrayList<>();

        if ((format.selectionFlags & C.SELECTION_FLAG_DEFAULT) != 0) {
            flags.add("default");
        }
        if ((format.selectionFlags & C.SELECTION_FLAG_FORCED) != 0) {
            flags.add("forced");
        }
        if ((format.roleFlags & C.ROLE_FLAG_MAIN) != 0) {
            flags.add("original");
        }
        if ((format.roleFlags & C.ROLE_FLAG_COMMENTARY) != 0) {
            flags.add("commentary");
        }
        if ((format.roleFlags & C.ROLE_FLAG_DESCRIBES_VIDEO) != 0) {
            flags.add("describes-video");
        }

        return "id=" + format.id + SEPARATOR
                + "title=\"" + (format.label != null ? format.label : "") + "\"" + SEPARATOR
                + "lang=" + format.language + SEPARATOR
                + "ch=" + format.channelCount + SEPARATOR
                + "codec=" + (format.codecs != null ? format.codecs : format.sampleMimeType) + SEPARATOR
                + "role=" + roleOf(format).name().toLowerCase(Locale.ROOT) + SEPARATOR
                + "flags=" + TextUtils.join(",", flags) + SEPARATOR
                + "selected=" + selected;
    }

    /** Every audio track of the file goes to the player log, one event each, so a report shows which track played and why */
    public static void logTracks(TrackGroupArray groups, TrackSelectionArray selections) {
        if (!UtubotPlayerLog.isEnabled()) {
            return;
        }

        Set<Format> selected = new HashSet<>();

        for (TrackSelection selection : selections.getAll()) {
            for (int i = 0; selection != null && i < selection.length(); i++) {
                selected.add(selection.getFormat(i));
            }
        }

        for (String line : describeAll(groups, selected)) {
            UtubotPlayerLog.event(LOG_EVENT, line);
        }
    }

    /** One line per audio track of the file, for the player log */
    @NonNull
    public static List<String> describeAll(TrackGroupArray groups, Set<Format> selected) {
        List<String> lines = new ArrayList<>();

        for (int g = 0; g < groups.length; g++) {
            TrackGroup group = groups.get(g);

            for (int t = 0; t < group.length; t++) {
                Format format = group.getFormat(t);

                if (format.sampleMimeType != null && format.sampleMimeType.startsWith("audio/")) {
                    lines.add(describe(format, selected.contains(format)));
                }
            }
        }

        return lines;
    }
}
