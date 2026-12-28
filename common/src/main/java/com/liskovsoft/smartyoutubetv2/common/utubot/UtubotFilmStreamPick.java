package com.liskovsoft.smartyoutubetv2.common.utubot;

import androidx.annotation.Nullable;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotRealDebridClient.Stream;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * The one rule for which stream of a film's list the viewer gets: Play and the Cuts button of the details page both ask it, so a cut is
 * built for the stream that then plays. The viewer's choice (a stream picked in the list or in the Cuts question) wins; without one it is
 * the best stream. Real-Debrid answers a file it is still downloading with a placeholder video: such a stream is passed over for the next
 * one, and an uncached one is never taken by itself. A stream whose address is one of the add-on's clips of a refused account (blocked,
 * limit) ends the walk: no other stream is tried, and {@link UtubotRealDebridClient.Pick#refused} says why.
 */
public final class UtubotFilmStreamPick {
    private UtubotFilmStreamPick() {
    }

    /** The stream that plays, or the refusal of the account that ended the walk; never null */
    public static UtubotRealDebridClient.Pick resolve(List<Stream> streams, @Nullable Stream chosen,
                                                      UtubotRealDebridClient.PlaceholderCheck check, @Nullable Runnable skipped) {
        int from = chosen == null ? 0 : Math.max(0, streams.indexOf(chosen));

        return UtubotRealDebridClient.firstPlayable(streams, from, check, skipped);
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

    /** Rows shown before "More streams…" in the question of which stream */
    public static final int SHORT_LIST = 5;

    /** Streams that look the same in the list (same chips line, size included); the first one stands for them */
    public static final class Group {
        public final Stream stream;
        public final int count;

        Group(Stream stream, int count) {
            this.stream = stream;
            this.count = count;
        }

        /** The row text: the chips line, "(x2)" for a group, and the mark on the stream Play uses */
        public String label(boolean playsNow) {
            return stream.chipsLine() + (count > 1 ? " (x" + count + ")" : "") + (playsNow ? "  (Play uses this)" : "");
        }
    }

    /**
     * The cached streams of a ranked list as rows: identical looking ones are one row, the stream Play uses ({@code playsNow}) is the first
     * row, the rest keep the ranking.
     */
    public static List<Group> groups(List<Stream> ranked, @Nullable Stream playsNow) {
        Map<String, List<Stream>> byLine = new LinkedHashMap<>();

        for (Stream stream : ranked) {
            if (!stream.isUncached()) {
                byLine.computeIfAbsent(stream.chipsLine(), k -> new ArrayList<>()).add(stream);
            }
        }

        List<Group> groups = new ArrayList<>();
        Group first = null;

        for (List<Stream> same : byLine.values()) {
            Group group = new Group(same.contains(playsNow) ? playsNow : same.get(0), same.size());

            if (first == null && same.contains(playsNow)) {
                first = group;
            } else {
                groups.add(group);
            }
        }

        if (first != null) {
            groups.add(0, first);
        }

        return groups;
    }

    /** The rows shown first: at most {@link #SHORT_LIST} */
    public static List<Group> shortList(List<Group> groups) {
        return groups.size() <= SHORT_LIST ? groups : new ArrayList<>(groups.subList(0, SHORT_LIST));
    }
}
