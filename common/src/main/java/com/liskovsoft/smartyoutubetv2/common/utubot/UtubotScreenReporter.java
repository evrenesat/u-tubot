package com.liskovsoft.smartyoutubetv2.common.utubot;

import androidx.annotation.Nullable;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;

import android.os.SystemClock;

import org.json.JSONObject;

import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;
import java.util.function.LongSupplier;

/**
 * Tells the owner's backend what this TV shows (ai/CONTRACT.md, "Screen state, frame and asks"). Every change of the screen, the focus,
 * the playback (play, pause, seek) arms one send after {@link #DEBOUNCE_MS}, and a send is forced {@link #MAX_DEBOUNCE_MS} after the
 * first unsent change even when changes keep arriving. A heartbeat resends every {@link #HEARTBEAT_MS} while the player plays and every
 * {@link #IDLE_HEARTBEAT_MS} on any other screen. Each document says how long ago its first unsent change happened (`changed_ago_ms`)
 * and how long ago the playback was read (`sampled_ago_ms`): elapsed time on this TV's monotonic clock, so no wall clock is compared. The scheduler is the app's main thread; the building and the post run on one background thread, which reads
 * the state when it runs, so a send that waits behind a newer one is dropped (latest wins). A failed post is silent: the next change
 * sends again.
 */
public final class UtubotScreenReporter {
    public static final long DEBOUNCE_MS = 1_000;
    public static final long MAX_DEBOUNCE_MS = 3_000;
    public static final long HEARTBEAT_MS = 30_000;
    public static final long IDLE_HEARTBEAT_MS = 60_000;
    private static final long NONE = -1;
    /** The backend clamps an age to this; the TV never sends more, so an hour of idling cannot make a report look odd */
    public static final long AGO_MAX_MS = 600_000;
    private static final long MS_PER_S = 1_000;
    private static final double IMDB_SCORE_MAX = 10;
    private static final double RATING_SCALE = 10;
    private static final double NO_RATING = -1;
    private static final int NO_PROGRESS = -1;
    private static final String SUBTITLE_SERIES = "Series";
    private static final String SUBTITLE_FILM = "Film";

    /** The facts of the screen, read when a send runs */
    public interface Source {
        /** The screen the app shows and its facts, or null when nothing is known yet */
        @Nullable
        Snapshot snapshot();

        /** Runs on the scheduler thread before each send, so a live player can be read where its API allows it */
        default void refresh() {
        }
    }

    /** What is on screen, as the reporter needs it */
    public static final class Snapshot {
        public final String screen;
        @Nullable
        public final String query;
        @Nullable
        public final UtubotScreenState.Card focused;
        public final List<UtubotScreenState.Card> visible;
        @Nullable
        public final UtubotScreenState.Playback playback;
        /** When the playback was read, on the monotonic clock of the reporter; negative when unknown */
        public final long sampledAtMs;
        /** The browse context: the section, the rows, the search filter and a details screen */
        public final UtubotScreenState.Extras extras;

        public Snapshot(String screen, @Nullable String query, @Nullable UtubotScreenState.Card focused,
                        List<UtubotScreenState.Card> visible, @Nullable UtubotScreenState.Playback playback) {
            this(screen, query, focused, visible, playback, NONE);
        }

        public Snapshot(String screen, @Nullable String query, @Nullable UtubotScreenState.Card focused,
                        List<UtubotScreenState.Card> visible, @Nullable UtubotScreenState.Playback playback, long sampledAtMs) {
            this(screen, query, focused, visible, playback, sampledAtMs, UtubotScreenState.Extras.NONE);
        }

        public Snapshot(String screen, @Nullable String query, @Nullable UtubotScreenState.Card focused,
                        List<UtubotScreenState.Card> visible, @Nullable UtubotScreenState.Playback playback, long sampledAtMs,
                        UtubotScreenState.Extras extras) {
            this.sampledAtMs = sampledAtMs;
            this.screen = screen;
            this.query = query;
            this.focused = focused;
            this.visible = visible;
            this.playback = playback;
            this.extras = extras;
        }
    }

    /** Posts one state document; a failure throws and is dropped by the reporter */
    public interface Poster {
        void post(String body) throws Exception;
    }

    private final UtubotScheduler mScheduler;
    private final Source mSource;
    private final Poster mPoster;
    private final UtubotSettings mSettings;
    private final ExecutorService mNetwork;
    private final AtomicInteger mWaiting = new AtomicInteger();
    private final Runnable mSend = this::sendNow;
    private final Runnable mHeartbeat = this::beat;
    private final LongSupplier mNow;
    private final AtomicLong mInFlightChangeAt = new AtomicLong(NONE);
    private long mFirstChangeAt = NONE;
    private volatile long mLastChangeAt = NONE;
    private boolean mIsPlaying;
    private boolean mBeating;
    private boolean mWasShared = true;

    public UtubotScreenReporter(UtubotScheduler scheduler, Source source, Poster poster, UtubotSettings settings) {
        this(scheduler, source, poster, settings, Executors.newSingleThreadExecutor(runnable -> {
            Thread thread = new Thread(runnable, "utubot-screen");
            thread.setDaemon(true);
            return thread;
        }));
    }

    UtubotScreenReporter(UtubotScheduler scheduler, Source source, Poster poster, UtubotSettings settings, ExecutorService network) {
        this(scheduler, source, poster, settings, network, SystemClock::elapsedRealtime);
    }

    UtubotScreenReporter(UtubotScheduler scheduler, Source source, Poster poster, UtubotSettings settings, ExecutorService network,
                         LongSupplier monotonicMs) {
        mNow = monotonicMs;
        mScheduler = scheduler;
        mSource = source;
        mPoster = poster;
        mSettings = settings;
        mNetwork = network;
    }

    /**
     * The screen, the focus or the playback changed: send once the change has settled, but at most {@link #MAX_DEBOUNCE_MS} after the
     * first change that has not been sent yet
     */
    public void changed() {
        long now = mNow.getAsLong();

        if (mFirstChangeAt == NONE) {
            mFirstChangeAt = now;
        }

        long untilForced = Math.max(0, MAX_DEBOUNCE_MS - (now - mFirstChangeAt));
        mScheduler.remove(mSend);
        mScheduler.postDelayed(mSend, Math.min(DEBOUNCE_MS, untilForced));
        startHeartbeat();
    }

    /**
     * The player started or stopped: its heartbeat is the faster one
     */
    public void setPlaying(boolean playing) {
        mIsPlaying = playing;

        if (mBeating) {
            mScheduler.remove(mHeartbeat);
            mScheduler.postDelayed(mHeartbeat, heartbeatMs());
        }

        changed();
    }

    private void startHeartbeat() {
        if (!mBeating) {
            mBeating = true;
            mScheduler.postDelayed(mHeartbeat, heartbeatMs());
        }
    }

    private long heartbeatMs() {
        return mIsPlaying ? HEARTBEAT_MS : IDLE_HEARTBEAT_MS;
    }

    private void beat() {
        Snapshot snapshot = mSource.snapshot();

        // The app left the front once and said so: no timer runs until the next change (the screen coming back) restarts it
        if (snapshot != null && UtubotScreenState.AWAY.equals(snapshot.screen)) {
            mBeating = false;
            return;
        }

        sendNow();
        mScheduler.postDelayed(mHeartbeat, heartbeatMs());
    }

    /**
     * Hands a send to the network thread; the sends that wait behind it are dropped, so the newest state goes out
     */
    private void sendNow() {
        mSource.refresh();

        if (mFirstChangeAt != NONE) {
            mLastChangeAt = mFirstChangeAt;
            mInFlightChangeAt.accumulateAndGet(mFirstChangeAt, (held, first) -> held == NONE ? first : Math.min(held, first));
            mFirstChangeAt = NONE;
        }

        mWaiting.incrementAndGet();
        mNetwork.execute(this::send);
    }

    private void send() {
        if (mWaiting.decrementAndGet() > 0) {
            return;
        }

        String body = build();

        if (body == null) {
            return;
        }

        try {
            mPoster.post(body);
        } catch (Exception e) {
            // Silent by design: the next change or heartbeat sends the state again
        }
    }

    @Nullable
    private String build() {
        boolean shared = mSettings.isScreenShareEnabled();

        if (!shared) {
            if (!mWasShared) {
                return null;
            }

            mWasShared = false;
            return UtubotScreenState.off().toString();
        }

        mWasShared = true;
        Snapshot snapshot = mSource.snapshot();

        if (snapshot == null) {
            return null;
        }

        long now = mNow.getAsLong();
        long changedAt = mInFlightChangeAt.getAndSet(NONE);

        if (changedAt == NONE) {
            changedAt = mLastChangeAt;
        }

        long changedAgo = changedAt == NONE ? UtubotScreenState.NO_AGO : Math.min(AGO_MAX_MS, Math.max(0, now - changedAt));
        long sampledAgo = snapshot.sampledAtMs == NONE ? UtubotScreenState.NO_AGO : Math.min(AGO_MAX_MS, Math.max(0, now - snapshot.sampledAtMs));
        JSONObject doc = UtubotScreenState.build(snapshot.screen, snapshot.query, snapshot.focused, snapshot.visible,
                snapshot.playback, System.currentTimeMillis() / (double) MS_PER_S, changedAgo, sampledAgo, snapshot.extras);
        return doc.toString();
    }

    /**
     * The card a video is shown as: a film or series poster, a channel or a playlist tile, or a YouTube video
     */
    @Nullable
    public static UtubotScreenState.Card cardOf(@Nullable Video video) {
        if (video == null) {
            return null;
        }

        if (video.filmCard != null) {
            return filmCardOf(video);
        }

        if (video.videoId == null || video.videoId.isEmpty()) {
            return channelCardOf(video);
        }

        return new UtubotScreenState.Card(UtubotScreenState.KIND_VIDEO, video.videoId, video.getTitle(), video.cardImageUrl,
                video.getAuthor(), Math.round(video.percentWatched));
    }

    /** A film or series poster: its id, its name and its poster; the subtitle is the kind, the year and the score the catalogue gave */
    @Nullable
    private static UtubotScreenState.Card filmCardOf(Video video) {
        UtubotFilmCard film = video.filmCard;

        if (film.id == null || film.id.isEmpty() || film.type == null || film.type.isEmpty()) {
            return null;
        }

        boolean series = UtubotStremioClient.TYPE_SERIES.equals(film.type);

        return new UtubotScreenState.Card(series ? UtubotScreenState.KIND_SERIES : UtubotScreenState.KIND_MOVIE, film.id,
                video.getTitle(), video.cardImageUrl, series ? SUBTITLE_SERIES : SUBTITLE_FILM, Math.round(video.percentWatched),
                film.year, ratingOf(film));
    }

    /** The IMDb score of the poster on the backend's 0 to 100 scale; -1 when this TV knows none or it is out of range */
    private static double ratingOf(UtubotFilmCard film) {
        double imdb = film.imdb;

        return imdb > 0 && imdb <= IMDB_SCORE_MAX ? Math.round(imdb * RATING_SCALE) : NO_RATING;
    }

    /** A channel or a playlist tile: its id and its title, with no video and no progress */
    @Nullable
    private static UtubotScreenState.Card channelCardOf(Video video) {
        if (video.isChannel() && video.channelId != null && !video.channelId.isEmpty()) {
            return new UtubotScreenState.Card(UtubotScreenState.KIND_CHANNEL, video.channelId, video.getTitle(), video.cardImageUrl,
                    null, NO_PROGRESS);
        }

        if (video.playlistId != null && !video.playlistId.isEmpty()) {
            return new UtubotScreenState.Card(UtubotScreenState.KIND_PLAYLIST, video.playlistId, video.getTitle(), video.cardImageUrl,
                    video.getAuthor(), NO_PROGRESS);
        }

        return null;
    }
}
