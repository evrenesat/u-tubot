package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;

import org.json.JSONObject;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotScreenReporterTest {
    private static final class Recorder implements UtubotScreenReporter.Poster {
        final List<String> bodies = new ArrayList<>();
        int failures;
        boolean failNext;

        @Override
        public void post(String body) throws Exception {
            if (failNext) {
                failNext = false;
                failures++;
                throw new java.io.IOException("unreachable");
            }

            bodies.add(body);
        }
    }

    private FakeScheduler mClock;
    private Recorder mPoster;
    private UtubotSettings mSettings;
    private UtubotScreenReporter.Snapshot mSnapshot;
    private ExecutorService mNetwork;
    private UtubotScreenReporter mReporter;

    @Before
    public void setUp() {
        Context context = RuntimeEnvironment.getApplication();
        mSettings = UtubotSettings.instance(context);
        StoredSettings.cleared(mSettings).commit();
        mClock = new FakeScheduler();
        mPoster = new Recorder();
        mSnapshot = new UtubotScreenReporter.Snapshot(UtubotScreenState.BROWSE, null, null, Collections.emptyList(), null);
        mNetwork = Executors.newSingleThreadExecutor();
        mReporter = new UtubotScreenReporter(mClock, () -> mSnapshot, mPoster, mSettings, mNetwork, mClock::now);
    }

    /** The network thread runs the posts; wait for it to go idle before the test looks at what was sent */
    private void drain() throws Exception {
        mNetwork.submit(() -> { }).get();
    }

    private void settle() throws Exception {
        mClock.advance(UtubotScreenReporter.DEBOUNCE_MS);
        drain();
    }

    private static JSONObject json(String body) throws Exception {
        return new JSONObject(body);
    }

    /** A poster card of the Films section, as {@link UtubotFilmsBrowse#card} builds it: a film id, no YouTube video */
    private static Video filmPoster(String type, String id, String title, String thumbnail, float progress, String year, double imdb) {
        Video video = new Video();
        UtubotFilmCard film = new UtubotFilmCard(type, id, title, thumbnail, 0, 0, year);
        film.imdb = imdb;
        video.filmCard = film;
        video.videoId = "film:" + id;
        video.title = title;
        video.cardImageUrl = thumbnail;
        video.percentWatched = progress;

        return video;
    }

    @Test
    public void aChangeSendsOnceAfterTheDebounce() throws Exception {
        mReporter.changed();

        mClock.advance(UtubotScreenReporter.DEBOUNCE_MS - 1);
        drain();
        assertTrue(mPoster.bodies.isEmpty());

        mClock.advance(1);
        drain();
        assertEquals(1, mPoster.bodies.size());
        assertEquals("browse", json(mPoster.bodies.get(0)).getString("screen"));
    }

    @Test
    public void changesInsideTheDebounceCollapseIntoOneSend() throws Exception {
        mReporter.changed();
        mClock.advance(400);
        mReporter.changed();
        mClock.advance(400);
        mSnapshot = new UtubotScreenReporter.Snapshot(UtubotScreenState.SEARCH, "jazz", null, Collections.emptyList(), null);
        mReporter.changed();
        settle();

        assertEquals(1, mPoster.bodies.size());
        JSONObject doc = json(mPoster.bodies.get(0));
        assertEquals("search", doc.getString("screen"));
        assertEquals("jazz", doc.getString("query"));
    }

    @Test
    public void theFactsAreReadWhenTheSendIsDue() throws Exception {
        mReporter.changed();
        mSnapshot = new UtubotScreenReporter.Snapshot(UtubotScreenState.CHANNEL, null, null, Collections.emptyList(), null);
        settle();

        assertEquals("channel", json(mPoster.bodies.get(0)).getString("screen"));
    }

    @Test
    public void aPlayingVideoSendsAHeartbeatEveryThirtySeconds() throws Exception {
        mSnapshot = new UtubotScreenReporter.Snapshot(UtubotScreenState.PLAYER, null, null,
                Collections.emptyList(), new UtubotScreenState.Playback("abcdefghijk", "T", 1, 100, false, null));
        mReporter.setPlaying(true);
        settle();
        int afterStart = mPoster.bodies.size();

        mClock.advance(UtubotScreenReporter.HEARTBEAT_MS);
        drain();
        assertEquals(afterStart + 1, mPoster.bodies.size());

        mClock.advance(UtubotScreenReporter.HEARTBEAT_MS);
        drain();
        assertEquals(afterStart + 2, mPoster.bodies.size());
    }

    @Test
    public void theHeartbeatCarriesThePositionOfTheMoment() throws Exception {
        final double[] position = {1};
        UtubotScreenReporter reporter = new UtubotScreenReporter(mClock, new UtubotScreenReporter.Source() {
            @Override
            public UtubotScreenReporter.Snapshot snapshot() {
                return new UtubotScreenReporter.Snapshot(UtubotScreenState.PLAYER, null, null, Collections.emptyList(),
                        new UtubotScreenState.Playback("abcdefghijk", "T", position[0], 1200, false, null));
            }

            @Override
            public void refresh() {
                position[0] += 30;
            }
        }, mPoster, mSettings, mNetwork, mClock::now);

        reporter.setPlaying(true);
        settle();
        mClock.advance(UtubotScreenReporter.HEARTBEAT_MS);
        drain();

        double first = json(mPoster.bodies.get(0)).getDouble("position_s");
        double second = json(mPoster.bodies.get(mPoster.bodies.size() - 1)).getDouble("position_s");
        assertTrue(second > first);
        assertEquals(first + 30, second, 0.001);
    }

    @Test
    public void afterThePlayerStopsTheHeartbeatSlowsToTheIdleOne() throws Exception {
        mReporter.setPlaying(true);
        mReporter.setPlaying(false);
        settle();
        int sent = mPoster.bodies.size();

        mClock.advance(UtubotScreenReporter.HEARTBEAT_MS);
        drain();
        assertEquals(sent, mPoster.bodies.size());

        mClock.advance(UtubotScreenReporter.IDLE_HEARTBEAT_MS - UtubotScreenReporter.HEARTBEAT_MS);
        drain();
        assertEquals(sent + 1, mPoster.bodies.size());
    }

    @Test
    public void aStaticScreenStillSendsAnIdleHeartbeat() throws Exception {
        mReporter.changed();
        settle();
        int sent = mPoster.bodies.size();

        mClock.advance(UtubotScreenReporter.IDLE_HEARTBEAT_MS);
        drain();
        mClock.advance(UtubotScreenReporter.IDLE_HEARTBEAT_MS);
        drain();

        assertEquals(sent + 2, mPoster.bodies.size());
    }

    @Test
    public void changesThatKeepArrivingStillSendThreeSecondsAfterTheFirst() throws Exception {
        long first = mClock.now();
        mReporter.changed();

        while (mPoster.bodies.isEmpty() && mClock.now() - first <= 10_000) {
            mClock.advance(800);
            drain();

            if (mPoster.bodies.isEmpty()) {
                mReporter.changed();
            }
        }

        assertEquals(1, mPoster.bodies.size());
        // The fake clock moves in 800 ms steps, so the build sees the first change a little older than the forced limit
        long ago = json(mPoster.bodies.get(0)).getLong("changed_ago_ms");
        assertTrue(String.valueOf(ago), ago >= UtubotScreenReporter.MAX_DEBOUNCE_MS && ago < UtubotScreenReporter.MAX_DEBOUNCE_MS + 800);
    }

    @Test
    public void changedAgoIsTheAgeOfTheFirstUnsentChangeNotTheLast() throws Exception {
        mReporter.changed();
        mClock.advance(700);
        mReporter.changed();
        mClock.advance(UtubotScreenReporter.DEBOUNCE_MS);
        drain();

        assertEquals(1, mPoster.bodies.size());
        long ago = json(mPoster.bodies.get(0)).getLong("changed_ago_ms");
        // The fake clock runs the send at 1700 ms, so the first change is that old
        assertEquals(1_700, ago);
    }

    @Test
    public void aHeartbeatReportsTheAgeOfTheLastChange() throws Exception {
        mReporter.changed();
        settle();
        mClock.advance(UtubotScreenReporter.IDLE_HEARTBEAT_MS);
        drain();

        JSONObject beat = json(mPoster.bodies.get(mPoster.bodies.size() - 1));
        // The network thread may read the fake clock before or after advance() finishes: the age is that of the change at 0
        long ago = beat.getLong("changed_ago_ms");
        assertTrue(String.valueOf(ago), ago >= UtubotScreenReporter.IDLE_HEARTBEAT_MS && ago <= UtubotScreenReporter.IDLE_HEARTBEAT_MS + UtubotScreenReporter.DEBOUNCE_MS);
    }

    @Test
    public void theDocumentCarriesSpeedAndTheAgeOfThePositionRead() throws Exception {
        long readAt = mClock.now();
        mSnapshot = new UtubotScreenReporter.Snapshot(UtubotScreenState.PLAYER, null, null, Collections.emptyList(),
                new UtubotScreenState.Playback("abcdefghijk", "T", 10, 100, false, null, 1.5), readAt);
        mReporter.changed();
        settle();

        JSONObject doc = json(mPoster.bodies.get(0));
        assertEquals(1.5, doc.getDouble("speed"), 0.0001);
        assertEquals(UtubotScreenReporter.DEBOUNCE_MS, doc.getLong("sampled_ago_ms"));
    }

    @Test
    public void aScreenWithoutPlaybackHasNoSampleAge() throws Exception {
        mReporter.changed();
        settle();

        assertFalse(json(mPoster.bodies.get(0)).has("sampled_ago_ms"));
    }

    @Test
    public void aHeartbeatElevenMinutesAfterTheLastChangeSendsTheCappedAge() throws Exception {
        mReporter.changed();
        settle();

        for (int i = 0; i < 11; i++) {
            mClock.advance(UtubotScreenReporter.IDLE_HEARTBEAT_MS);
            drain();
        }

        long ago = json(mPoster.bodies.get(mPoster.bodies.size() - 1)).getLong("changed_ago_ms");
        assertEquals(UtubotScreenReporter.AGO_MAX_MS, ago);
    }

    @Test
    public void awayStopsTheHeartbeatTimerAndTheNextChangeRestartsIt() throws Exception {
        mSnapshot = new UtubotScreenReporter.Snapshot(UtubotScreenState.AWAY, null, null, Collections.emptyList(), null);
        mReporter.changed();
        settle();
        mClock.advance(UtubotScreenReporter.IDLE_HEARTBEAT_MS);
        drain();
        assertEquals(0, mClock.pending());

        mSnapshot = new UtubotScreenReporter.Snapshot(UtubotScreenState.BROWSE, null, null, Collections.emptyList(), null);
        mReporter.changed();
        settle();
        assertEquals(2, mPoster.bodies.size());
        assertTrue(mClock.pending() > 0);
    }

    @Test
    public void awayIsSentOnceAndThenTheHeartbeatStaysQuiet() throws Exception {
        mSnapshot = new UtubotScreenReporter.Snapshot(UtubotScreenState.AWAY, null, null, Collections.emptyList(), null);
        mReporter.changed();
        settle();

        assertEquals(1, mPoster.bodies.size());
        assertEquals("away", json(mPoster.bodies.get(0)).getString("screen"));

        mClock.advance(UtubotScreenReporter.IDLE_HEARTBEAT_MS * 3);
        drain();
        assertEquals(1, mPoster.bodies.size());
    }

    @Test
    public void aSendThatWaitsIsReplacedByTheNewestState() throws Exception {
        UtubotScreenReporter.Snapshot first = new UtubotScreenReporter.Snapshot(UtubotScreenState.BROWSE, null, null, Collections.emptyList(), null);
        UtubotScreenReporter.Snapshot second = new UtubotScreenReporter.Snapshot(UtubotScreenState.SEARCH, "newest", null, Collections.emptyList(), null);

        // Two sends reach the network thread before it runs either: only the newest body goes out
        java.util.concurrent.CountDownLatch gate = new java.util.concurrent.CountDownLatch(1);
        mNetwork.submit(() -> {
            try {
                gate.await(5, TimeUnit.SECONDS);
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
            }
        });

        mSnapshot = first;
        mReporter.changed();
        mClock.advance(UtubotScreenReporter.DEBOUNCE_MS);
        mSnapshot = second;
        mReporter.changed();
        mClock.advance(UtubotScreenReporter.DEBOUNCE_MS);
        gate.countDown();
        drain();

        assertEquals(1, mPoster.bodies.size());
        assertEquals("newest", json(mPoster.bodies.get(0)).getString("query"));
    }

    @Test
    public void aFailedPostIsSilentAndTheNextChangeSendsAgain() throws Exception {
        mPoster.failNext = true;
        mReporter.changed();
        settle();

        assertEquals(1, mPoster.failures);
        assertTrue(mPoster.bodies.isEmpty());

        mReporter.changed();
        settle();
        assertEquals(1, mPoster.bodies.size());
    }

    @Test
    public void whenShareIsOffOneOtherScreenIsSentAndNothingMore() throws Exception {
        mSettings.setScreenShareEnabled(false);
        mSnapshot = new UtubotScreenReporter.Snapshot(UtubotScreenState.PLAYER, null, null, Collections.emptyList(),
                new UtubotScreenState.Playback("abcdefghijk", "T", 3, 100, false, null));

        mReporter.changed();
        settle();
        mReporter.changed();
        settle();
        mReporter.setPlaying(true);
        settle();
        mClock.advance(UtubotScreenReporter.HEARTBEAT_MS * 2);
        drain();

        assertEquals(1, mPoster.bodies.size());
        JSONObject doc = json(mPoster.bodies.get(0));
        assertEquals(1, doc.length());
        assertEquals("other", doc.getString("screen"));
        assertFalse(doc.has("video_id"));
    }

    @Test
    public void sharingBackOnSendsTheScreenAgain() throws Exception {
        mSettings.setScreenShareEnabled(false);
        mReporter.changed();
        settle();

        mSettings.setScreenShareEnabled(true);
        mReporter.changed();
        settle();

        assertEquals(2, mPoster.bodies.size());
        assertEquals("browse", json(mPoster.bodies.get(1)).getString("screen"));
    }

    @Test
    public void noSnapshotYetSendsNothing() throws Exception {
        mSnapshot = null;
        mReporter.changed();
        settle();

        assertTrue(mPoster.bodies.isEmpty());
    }

    @Test
    public void theFactsAndThePostAreRunOnTheNetworkThreadNotTheScheduler() throws Exception {
        List<String> threads = new ArrayList<>();
        UtubotScreenReporter reporter = new UtubotScreenReporter(mClock, () -> {
            threads.add(Thread.currentThread().getName());
            return mSnapshot;
        }, mPoster, mSettings, mNetwork, mClock::now);

        reporter.changed();
        settle();

        assertEquals(1, threads.size());
        assertFalse(Thread.currentThread().getName().equals(threads.get(0)));
        assertEquals(1, mPoster.bodies.size());
    }

    @Test
    public void aFilmCardIsTheFilmKindWithItsIdTitleThumbnailAndFilmSubtitle() {
        Video poster = filmPoster("movie", "tt0111161", "The Shawshank Redemption", "https://img.example/p.jpg", -1, "1994", 9.3);

        UtubotScreenState.Card card = UtubotScreenReporter.cardOf(poster);

        assertEquals(UtubotScreenState.KIND_MOVIE, card.kind);
        assertEquals("tt0111161", card.videoId);
        assertEquals("The Shawshank Redemption", card.title);
        assertEquals("https://img.example/p.jpg", card.thumbnail);
        assertEquals("Film", card.subtitle);
        assertEquals("1994", card.year);
        assertEquals(93, card.rating, 0.0);
        assertEquals(-1, card.progress);
    }

    @Test
    public void aSeriesCardIsTheSeriesKindWithItsSubtitleFromTheKindNotTheChip() {
        Video poster = filmPoster("series", "tt0944947", "Game of Thrones", "", 40, "2011", 0);
        poster.secondTitle = "S02E05";

        UtubotScreenState.Card card = UtubotScreenReporter.cardOf(poster);

        assertEquals(UtubotScreenState.KIND_SERIES, card.kind);
        assertEquals("tt0944947", card.videoId);
        assertEquals("Series", card.subtitle);
        assertEquals("2011", card.year);
        assertEquals(-1, card.rating, 0.0);
        assertEquals(40, card.progress);
    }

    @Test
    public void aFilmRatingOnTheTenPointScaleIsSentOnTheHundredPointOne() {
        Video poster = filmPoster("movie", "tt1", "One", "", -1, "2000", 8.1);

        assertEquals(81, UtubotScreenReporter.cardOf(poster).rating, 0.0);
    }

    @Test
    public void aFilmRatingAboveTenIsNoRating() {
        Video poster = filmPoster("movie", "tt1", "One", "", -1, "2000", 11);

        assertEquals(-1, UtubotScreenReporter.cardOf(poster).rating, 0.0);
    }

    @Test
    public void aFilmCardWithNoRatingHasNoRating() {
        Video poster = filmPoster("movie", "tt1", "One", "", -1, "", 0);

        UtubotScreenState.Card card = UtubotScreenReporter.cardOf(poster);

        assertEquals(-1, card.rating, 0.0);
        assertEquals("", card.year);
    }

    @Test
    public void aFilmCardWithNoIdIsNoCard() {
        Video poster = filmPoster("movie", "", "One", "", -1, "2000", 0);

        assertNull(UtubotScreenReporter.cardOf(poster));
    }

    @Test
    public void aChannelCardIsTheChannelKindWithItsIdAndNoProgress() {
        Video channel = new Video();
        channel.channelId = "UCabcdefghijklmnopqrstuv";
        channel.title = "A channel";
        channel.cardImageUrl = "https://img.example/c.jpg";

        UtubotScreenState.Card card = UtubotScreenReporter.cardOf(channel);

        assertEquals(UtubotScreenState.KIND_CHANNEL, card.kind);
        assertEquals("UCabcdefghijklmnopqrstuv", card.videoId);
        assertEquals("A channel", card.title);
        assertEquals("https://img.example/c.jpg", card.thumbnail);
        assertEquals(-1, card.progress);
    }

    @Test
    public void aPlaylistCardIsThePlaylistKindWithItsIdAndAuthor() {
        Video playlist = new Video();
        playlist.playlistId = "PLxyz";
        playlist.title = "A list";
        playlist.author = "Me";

        UtubotScreenState.Card card = UtubotScreenReporter.cardOf(playlist);

        assertEquals(UtubotScreenState.KIND_PLAYLIST, card.kind);
        assertEquals("PLxyz", card.videoId);
        assertEquals("A list", card.title);
        assertEquals("Me", card.subtitle);
        assertEquals(-1, card.progress);
    }

    @Test
    public void aPlainVideoCardIsTheVideoKindWithProgressAndAuthor() {
        Video video = new Video();
        video.videoId = "abcdefghijk";
        video.title = "A video";
        video.cardImageUrl = "https://img.example/v.jpg";
        video.author = "Channel name";
        video.percentWatched = 42.4f;

        UtubotScreenState.Card card = UtubotScreenReporter.cardOf(video);

        assertEquals(UtubotScreenState.KIND_VIDEO, card.kind);
        assertEquals("abcdefghijk", card.videoId);
        assertEquals("A video", card.title);
        assertEquals("https://img.example/v.jpg", card.thumbnail);
        assertEquals("Channel name", card.subtitle);
        assertEquals(42, card.progress);
    }

    @Test
    public void noVideoIsNoCard() {
        assertNull(UtubotScreenReporter.cardOf(null));
    }

    @Test
    public void theDebounceAndHeartbeatHaveTheSpecifiedValues() {
        assertEquals(1_000, UtubotScreenReporter.DEBOUNCE_MS);
        assertEquals(30_000, UtubotScreenReporter.HEARTBEAT_MS);
        assertEquals(60_000, UtubotScreenReporter.IDLE_HEARTBEAT_MS);
        assertEquals(3_000, UtubotScreenReporter.MAX_DEBOUNCE_MS);
    }
}
