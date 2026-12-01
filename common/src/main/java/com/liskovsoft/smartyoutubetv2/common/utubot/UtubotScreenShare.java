package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.annotation.SuppressLint;
import android.content.Context;

import androidx.annotation.Nullable;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

/**
 * The app-wide facts the screen reporter sends (see {@link UtubotScreenReporter}): which screen is up, the card in focus, the cards on
 * screen, the search text and the playback. The TV's screens set these from their main thread and call {@link #changed()}; nothing here
 * touches the network.
 */
public final class UtubotScreenShare {
    @SuppressLint("StaticFieldLeak")
    private static UtubotScreenReporter sReporter;
    private static volatile String sScreen = UtubotScreenState.OTHER;
    @Nullable private static volatile String sQuery;
    @Nullable private static volatile UtubotScreenState.Card sFocused;
    private static volatile List<UtubotScreenState.Card> sVisible = Collections.emptyList();
    @Nullable private static volatile UtubotScreenState.Playback sPlayback;

    private UtubotScreenShare() {
    }

    /**
     * The reporter for this process; created on the first call, on the app's main thread, posting with the app's connection
     */
    public static synchronized UtubotScreenReporter reporter(Context context) {
        if (sReporter == null) {
            UtubotSettings settings = UtubotSettings.instance(context);
            sReporter = new UtubotScreenReporter(UtubotScheduler.mainThread(), UtubotScreenShare::snapshot,
                    body -> new UtubotClient(settings.getUrl(), settings.getToken()).quiet().postDeviceScreen(body),
                    settings);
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
     * A screen came up: the browse, search, channel, player, film or settings kind. The search text is kept only on a search screen
     */
    public static void setScreen(String screen) {
        sScreen = screen;

        if (!UtubotScreenState.SEARCH.equals(screen)) {
            sQuery = null;
        }

        sVisible = Collections.emptyList();
        changed();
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
     * The card in focus changed (null when the focus is not on a card) and the cards on screen
     */
    public static void setFocus(@Nullable Video video, List<Video> visible) {
        sFocused = UtubotScreenReporter.cardOf(video);
        List<UtubotScreenState.Card> cards = new ArrayList<>(Math.min(visible.size(), UtubotScreenState.VISIBLE_MAX));

        for (Video item : visible) {
            if (cards.size() >= UtubotScreenState.VISIBLE_MAX) {
                break;
            }

            UtubotScreenState.Card card = UtubotScreenReporter.cardOf(item);

            if (card != null) {
                cards.add(card);
            }
        }

        sVisible = Collections.unmodifiableList(cards);
        changed();
    }

    /**
     * The player's facts changed (a video or film loaded, play, pause, seek); null when nothing plays
     */
    public static void setPlayback(@Nullable UtubotScreenState.Playback playback) {
        sPlayback = playback;
        changed();
    }

    static void changed() {
        UtubotScreenReporter reporter = sReporter;

        if (reporter != null) {
            reporter.changed();
        }
    }

    public static UtubotScreenReporter.Snapshot snapshot() {
        return new UtubotScreenReporter.Snapshot(sScreen, sQuery, sFocused, sVisible, sPlayback);
    }
}
