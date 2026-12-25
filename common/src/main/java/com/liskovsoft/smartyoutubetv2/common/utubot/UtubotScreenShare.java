package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.annotation.SuppressLint;
import android.content.Context;
import android.os.SystemClock;

import androidx.annotation.Nullable;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.views.PlaybackView;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.selector.FormatItem;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.function.Supplier;

/**
 * The app-wide facts the screen reporter sends (see {@link UtubotScreenReporter}): which screen is up, the card in focus, the cards on
 * screen, the section, the rows and a details screen of what is browsed, the search text and its filter, and the playback. The TV's
 * screens set these from their main thread and call {@link #changed()}; nothing here touches the network.
 */
public final class UtubotScreenShare {
    private static final double MS_PER_S = 1_000.0;
    @SuppressLint("StaticFieldLeak")
    private static UtubotScreenReporter sReporter;
    private static volatile String sScreen = UtubotScreenState.OTHER;
    @Nullable private static volatile String sQuery;
    @Nullable private static volatile UtubotScreenState.Card sFocused;
    private static volatile List<UtubotScreenState.Card> sVisible = Collections.emptyList();
    @Nullable private static volatile UtubotScreenState.Section sSection;
    private static volatile List<UtubotScreenState.Row> sRows = Collections.emptyList();
    @Nullable private static volatile UtubotScreenState.Detail sDetail;
    @Nullable private static volatile String sFilter;
    @Nullable private static volatile UtubotScreenState.Playback sPlayback;
    @Nullable private static volatile PlaybackView sPlayer;
    @SuppressLint("StaticFieldLeak")
    @Nullable private static volatile Supplier<UtubotScreenState.Card> sNextResolver;
    private static volatile long sSampledAtMs = -1;

    private UtubotScreenShare() {
    }

    /**
     * The reporter for this process; created on the first call, on the app's main thread, posting with the app's connection
     */
    public static synchronized UtubotScreenReporter reporter(Context context) {
        if (sReporter == null) {
            UtubotSettings settings = UtubotSettings.instance(context);
            sReporter = new UtubotScreenReporter(UtubotScheduler.mainThread(), new UtubotScreenReporter.Source() {
                @Override
                public UtubotScreenReporter.Snapshot snapshot() {
                    return UtubotScreenShare.snapshot();
                }

                @Override
                public void refresh() {
                    refreshPlayback();
                }
            }, body -> new UtubotClient(settings.getUrl(), settings.getToken()).quiet().postDeviceScreen(body), settings);
        }

        return sReporter;
    }


    /**
     * The player started or stopped: the heartbeat runs only while it plays
     */
    public static void setPlaying(Context context, boolean playing) {
        reporter(context).setPlaying(playing);
    }

    /**
     * The player started or stopped through the reporter this process already has (no call to create one: the screen facts have no
     * context here). A no-op until the reporter exists.
     */
    static void setPlaying(boolean playing) {
        UtubotScreenReporter reporter = sReporter;
        if (reporter != null) {
            reporter.setPlaying(playing);
        }
    }

    /**
     * A screen came up: the browse, search, channel, player, film or settings kind. The search text is kept only on a search screen;
     * the section and the rows belong to the screen that leaves them, while a details screen is kept, since the activity that reports
     * its kind may run after the one that set it and clears the details itself when it pauses; leaving a player or a film clears its
     * playback and stops its heartbeat, since those belong to the player, not the screen
     */
    public static void setScreen(String screen) {
        sScreen = screen;

        if (!UtubotScreenState.SEARCH.equals(screen)) {
            sQuery = null;
        }

        sFocused = null;
        sVisible = Collections.emptyList();
        sSection = null;
        sRows = Collections.emptyList();

        // Leaving a player or a film: its facts and the heartbeat belong to it, not to the screen that replaces it
        if (!UtubotScreenState.PLAYER.equals(screen) && !UtubotScreenState.FILM.equals(screen)) {
            setPlayback(null, null);
            setPlaying(false);
        }

        changed();
    }

    /**
     * The app left the front (the caller has waited out the switch from one screen to another): reported once as the `away` screen, so
     * an answer asked later knows the TV was not showing the app. The player's facts are kept, so the player that comes back still
     * reports its video; the browse, the rows and a details screen are not, so no stale one is left for the next question, and the
     * next screen that comes up replaces `away`
     */
    public static void setAway() {
        sScreen = UtubotScreenState.AWAY;
        sQuery = null;
        sFocused = null;
        sVisible = Collections.emptyList();
        sSection = null;
        sRows = Collections.emptyList();
        sDetail = null;
        changed();
    }

    /**
     * True while the last reported screen is `away`
     */
    public static boolean isAway() {
        return UtubotScreenState.AWAY.equals(sScreen);
    }

    /**
     * The search text changed (null or empty when it is cleared)
     */
    public static void setQuery(@Nullable String query) {
        sQuery = query == null || query.isEmpty() ? null : query;
        changed();
    }

    /**
     * True while a film plays: the player's screen is then the film screen
     */
    public static boolean isFilmPlaying() {
        UtubotScreenState.Playback playback = sPlayback;
        return playback != null && playback.film != null;
    }

    /**
     * The card in focus changed (null when the focus is not on a card, any kind the state takes) and the cards on screen, of which
     * only the YouTube videos are kept: a film, series, channel or playlist card is a row card
     */
    public static void setFocus(@Nullable Video video, List<Video> visible) {
        sFocused = UtubotScreenReporter.cardOf(video);
        List<UtubotScreenState.Card> cards = new ArrayList<>(Math.min(visible.size(), UtubotScreenState.VISIBLE_MAX));

        for (Video item : visible) {
            if (cards.size() >= UtubotScreenState.VISIBLE_MAX) {
                break;
            }

            UtubotScreenState.Card card = UtubotScreenReporter.cardOf(item);

            if (card != null && UtubotScreenState.KIND_VIDEO.equals(card.kind)) {
                cards.add(card);
            }
        }

        sVisible = Collections.unmodifiableList(cards);
        changed();
    }

    /**
     * The rows of the section on screen and their cards, with the row that holds the focus (see {@link UtubotScreenState.Row})
     */
    public static void setRows(List<UtubotScreenState.Row> rows) {
        sRows = Collections.unmodifiableList(new ArrayList<>(rows));
        changed();
    }

    /**
     * The section the viewer is in (null when none is known)
     */
    public static void setSection(@Nullable UtubotScreenState.Section section) {
        sSection = section;
        changed();
    }

    /**
     * The details screen of a film or series (null when none is up)
     */
    public static void setDetail(@Nullable UtubotScreenState.Detail detail) {
        sDetail = detail;
        changed();
    }

    /**
     * The search filter of the search screen: the text of the box and the chosen result filter (null when none). It is kept across a
     * player or channel round trip made from the search screen and sent only while that screen is up
     */
    public static void setFilter(@Nullable String filter) {
        sFilter = filter == null || filter.isEmpty() ? null : filter;
        changed();
    }

    /**
     * The player's facts changed (a video or film loaded, play, pause, seek); null when nothing plays. The player is read again before
     * each send, so the position is live while it runs
     */
    public static void setPlayback(@Nullable UtubotScreenState.Playback playback, @Nullable PlaybackView player) {
        sPlayback = playback;
        sPlayer = playback == null ? null : player;

        if (playback == null) {
            sNextResolver = null;
        }

        sSampledAtMs = playback == null ? -1 : SystemClock.elapsedRealtime();
        changed();
    }

    /**
     * The player pushes how it resolves the video that plays next (its queue, then the autoplay suggestion), so the refresh below reads
     * it live before each send; it belongs to the playback and is cleared when the playback clears
     */
    static void setNextResolver(@Nullable Supplier<UtubotScreenState.Card> nextResolver) {
        sNextResolver = nextResolver;
    }

    /**
     * Re-reads the live position, duration and paused state of the player, and the video that plays next through the resolver the
     * player pushed (it is often known only some seconds after the start); runs on the main thread before a send
     */
    static void refreshPlayback() {
        PlaybackView player = sPlayer;
        UtubotScreenState.Playback playback = sPlayback;

        if (player == null || playback == null) {
            return;
        }

        UtubotScreenState.Playback next = playback.at(player.getPositionMs() / MS_PER_S, player.getDurationMs() / MS_PER_S, !player.isPlaying(), player.getSpeed());

        if (next.film != null) {
            next = next.withSubtitles(hasSubtitleTrack(player)
                    ? UtubotFilmCaptions.subtitleLines(next.film.videoId())
                    : Collections.<UtubotScreenState.Line>emptyList());
        } else {
            Supplier<UtubotScreenState.Card> nextResolver = sNextResolver;
            next = next.withNext(nextResolver == null ? null : nextResolver.get());
        }

        sPlayback = next;
        sSampledAtMs = SystemClock.elapsedRealtime();
    }

    /** A subtitle track is selected on the player (the default entry is none), as the film's subtitle choice reads it */
    private static boolean hasSubtitleTrack(PlaybackView player) {
        FormatItem selected = player.getSubtitleFormat();

        return selected != null && !selected.isDefault() && selected.getFormatId() != null;
    }

    static void changed() {
        UtubotScreenReporter reporter = sReporter;

        if (reporter != null) {
            reporter.changed();
        }
    }

    public static UtubotScreenReporter.Snapshot snapshot() {
        // The query is for a search screen: keep it, but send it only while one is up (it may be set before the screen is)
        String query = UtubotScreenState.SEARCH.equals(sScreen) ? sQuery : null;
        String filter = UtubotScreenState.SEARCH.equals(sScreen) ? sFilter : null;
        return new UtubotScreenReporter.Snapshot(sScreen, query, sFocused, sVisible, sPlayback, sSampledAtMs,
                new UtubotScreenState.Extras(sSection, sRows, filter, sDetail));
    }
}
