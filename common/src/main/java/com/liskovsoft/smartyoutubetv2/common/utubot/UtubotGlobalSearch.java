package com.liskovsoft.smartyoutubetv2.common.utubot;

import androidx.annotation.Nullable;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.EnumMap;
import java.util.EnumSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * The rules of the one search (#392): which rows exist, in which order they stand, what a chip keeps, and which row a YouTube result
 * belongs to. No Android here, so the fan-out, the order and the chips are unit-tested as plain Java.
 */
public final class UtubotGlobalSearch {
    /** A video of this length or shorter is a "short video"; a longer one (or one of unknown length) is a "video" */
    public static final long SHORT_VIDEO_MAX_MS = 4 * 60_000L;
    /** Cards per row in the All view; the row then ends with a "More" card that opens the chip of its kind */
    public static final int ALL_ROW_LIMIT = 10;
    /** Row ids start here, so they never meet the id of a section or a group of the player */
    public static final int ROW_ID_BASE = 39200;

    public enum Source { STREMIO, YOUTUBE }

    /** One row of the results, in the order of a search that starts anywhere but in Films (see {@link #order}) */
    public enum Kind {
        SERIES("Series", Source.STREMIO),
        FILMS("Films", Source.STREMIO),
        VIDEOS("Videos", Source.YOUTUBE),
        SHORT_VIDEOS("Short videos", Source.YOUTUBE),
        SHORTS("Shorts", Source.YOUTUBE),
        PLAYLISTS("Playlists", Source.YOUTUBE),
        CHANNELS("Channels", Source.YOUTUBE);

        public final String title;
        public final Source source;

        Kind(String title, Source source) {
            this.title = title;
            this.source = source;
        }

        public int rowId() {
            return ROW_ID_BASE + ordinal();
        }
    }

    /** The category row at the top: All, then one press narrows the results to what the chip names */
    public enum Chip {
        ALL("All", EnumSet.allOf(Kind.class)),
        FILMS("Films", EnumSet.of(Kind.FILMS)),
        SERIES("Series", EnumSet.of(Kind.SERIES)),
        YOUTUBE("YouTube", EnumSet.of(Kind.VIDEOS, Kind.SHORT_VIDEOS, Kind.SHORTS, Kind.PLAYLISTS, Kind.CHANNELS)),
        SHORTS("Shorts", EnumSet.of(Kind.SHORT_VIDEOS, Kind.SHORTS)),
        PLAYLISTS("Playlists", EnumSet.of(Kind.PLAYLISTS)),
        CHANNELS("Channels", EnumSet.of(Kind.CHANNELS));

        public final String label;
        private final Set<Kind> mKinds;

        Chip(String label, Set<Kind> kinds) {
            this.label = label;
            mKinds = kinds;
        }

        public boolean includes(Kind kind) {
            return mKinds.contains(kind);
        }

        /** The chip a "More" card of a row opens: the one chip that holds the kind and nothing else of another source */
        public static Chip moreOf(Kind kind) {
            switch (kind) {
                case FILMS:
                    return FILMS;
                case SERIES:
                    return SERIES;
                case SHORT_VIDEOS:
                case SHORTS:
                    return SHORTS;
                case PLAYLISTS:
                    return PLAYLISTS;
                case CHANNELS:
                    return CHANNELS;
                default:
                    return YOUTUBE;
            }
        }
    }

    /**
     * {@code EMPTY}: the row has no place (its source is off, or it answered with nothing and no note carries it).
     * {@code NOTHING}: the source answered and held no card, so one row says so instead of the screen going blank (UTB-1250).
     */
    public enum State { LOADING, READY, EMPTY, NOTHING, ERROR }

    private UtubotGlobalSearch() {
    }

    /**
     * The rows from top to bottom. A search opened in Films puts the film rows first, every other one the YouTube rows first; the
     * scope is All either way. {@code seriesFirst}: the add-on ranks the series above the films for these words (Dexter).
     */
    public static List<Kind> order(UtubotSearchRoute.Target origin, boolean seriesFirst) {
        List<Kind> films = seriesFirst ? Arrays.asList(Kind.SERIES, Kind.FILMS) : Arrays.asList(Kind.FILMS, Kind.SERIES);
        List<Kind> youTube = Arrays.asList(Kind.VIDEOS, Kind.SHORT_VIDEOS, Kind.SHORTS, Kind.PLAYLISTS, Kind.CHANNELS);
        List<Kind> result = new ArrayList<>();

        result.addAll(origin == UtubotSearchRoute.Target.FILMS ? films : youTube);
        result.addAll(origin == UtubotSearchRoute.Target.FILMS ? youTube : films);

        return result;
    }

    /** The row a YouTube result belongs to, from what it is (never a film) */
    public static Kind classify(boolean isChannel, boolean isPlaylist, boolean isShorts, long durationMs) {
        if (isChannel) {
            return Kind.CHANNELS;
        }

        if (isPlaylist) {
            return Kind.PLAYLISTS;
        }

        if (isShorts) {
            return Kind.SHORTS;
        }

        return durationMs > 0 && durationMs <= SHORT_VIDEO_MAX_MS ? Kind.SHORT_VIDEOS : Kind.VIDEOS;
    }

    private static final java.util.regex.Pattern HTTP_CODE = java.util.regex.Pattern.compile("HTTP \\d{3}");

    /** What a failed row says under its title, short enough for a card: the HTTP code when the error has one, else a plain word */
    public static String reasonOf(@Nullable String message) {
        java.util.regex.Matcher matcher = HTTP_CODE.matcher(message != null ? message : "");

        return matcher.find() ? matcher.group() : "No answer";
    }

    /** How many cards a row shows under this chip; the rest is behind "More" (All) or paging (a chip) */
    public static int limit(Chip chip) {
        return chip == Chip.ALL ? ALL_ROW_LIMIT : Integer.MAX_VALUE;
    }

    /**
     * What is on screen and where. Every row of a chip is there from the start (loading), fills when its source answers, and goes when
     * its source has nothing. {@link #positionOf} is the place of a row among the rows on screen, so a row that arrives late lands
     * between the rows around it, not at the end.
     */
    public static final class Board {
        private final UtubotSearchRoute.Target mOrigin;
        private final Map<Kind, State> mStates = new EnumMap<>(Kind.class);
        private Chip mChip;
        private boolean mSeriesFirst;

        /** @param sources the sources that exist now (Stremio only when Films is on and the backend is set); rows of others never show */
        public Board(UtubotSearchRoute.Target origin, Chip chip, Set<Source> sources) {
            mOrigin = origin;
            mChip = chip;

            for (Kind kind : Kind.values()) {
                mStates.put(kind, sources.contains(kind.source) ? State.LOADING : State.EMPTY);
            }
        }

        public Chip chip() {
            return mChip;
        }

        public void setChip(Chip chip) {
            mChip = chip;
        }

        public State state(Kind kind) {
            return mStates.get(kind);
        }

        public void set(Kind kind, State state) {
            mStates.put(kind, state);
        }

        /** True when the order of the rows changed */
        public boolean setSeriesFirst(boolean seriesFirst) {
            boolean changed = mSeriesFirst != seriesFirst;
            mSeriesFirst = seriesFirst;
            return changed;
        }

        public List<Kind> order() {
            return UtubotGlobalSearch.order(mOrigin, mSeriesFirst);
        }

        /** Whether the row is on screen: the chip keeps its kind and its source has not said "nothing" */
        public boolean isShown(Kind kind) {
            return mChip.includes(kind) && mStates.get(kind) != State.EMPTY;
        }

        /**
         * The one row that carries the note of a source that answered with nothing: its first row on screen, or null when the chip keeps
         * none of them. Asked while the rows of the source are still {@link State#LOADING} (see {@code SearchPresenter}).
         */
        public Kind noteRow(Source source) {
            for (Kind kind : order()) {
                if (kind.source == source && isShown(kind)) {
                    return kind;
                }
            }

            return null;
        }

        /**
         * The first row of a source the chip keeps, whatever its state: where the note of a source that answered with nothing goes when
         * the chip changes after the answer (the rows beside it then hold nothing, UTB-1250). Null when the chip keeps none.
         */
        public Kind noteKind(Source source) {
            for (Kind kind : order()) {
                if (kind.source == source && mChip.includes(kind)) {
                    return kind;
                }
            }

            return null;
        }

        /** The rows on screen, top to bottom */
        public List<Kind> shown() {
            List<Kind> result = new ArrayList<>();

            for (Kind kind : order()) {
                if (isShown(kind)) {
                    result.add(kind);
                }
            }

            return Collections.unmodifiableList(result);
        }

        /** The index the row has (or would have) among the rows on screen */
        public int positionOf(Kind kind) {
            int position = 0;

            for (Kind other : order()) {
                if (other == kind) {
                    break;
                }

                if (isShown(other)) {
                    position++;
                }
            }

            return position;
        }
    }
}
