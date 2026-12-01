package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;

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
        mReporter = new UtubotScreenReporter(mClock, () -> mSnapshot, mPoster, mSettings, mNetwork);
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
        }, mPoster, mSettings, mNetwork);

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
    public void noHeartbeatAfterThePlayerStops() throws Exception {
        mReporter.setPlaying(true);
        mReporter.setPlaying(false);
        settle();
        int sent = mPoster.bodies.size();

        mClock.advance(UtubotScreenReporter.HEARTBEAT_MS * 3);
        drain();

        assertEquals(sent, mPoster.bodies.size());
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
        }, mPoster, mSettings, mNetwork);

        reporter.changed();
        settle();

        assertEquals(1, threads.size());
        assertFalse(Thread.currentThread().getName().equals(threads.get(0)));
        assertEquals(1, mPoster.bodies.size());
    }

    @Test
    public void theDebounceAndHeartbeatHaveTheSpecifiedValues() {
        assertEquals(1_000, UtubotScreenReporter.DEBOUNCE_MS);
        assertEquals(30_000, UtubotScreenReporter.HEARTBEAT_MS);
    }
}
