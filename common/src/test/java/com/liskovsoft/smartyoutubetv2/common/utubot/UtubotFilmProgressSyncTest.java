package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;
import android.content.ContextWrapper;
import android.content.SharedPreferences;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmProgressSync.Feed;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmProgressSync.Refused;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsProgress.Entry;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotProgressConflicts.Conflict;

import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import org.json.JSONException;
import org.json.JSONObject;

import java.io.IOException;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertSame;
import static org.junit.Assert.assertTrue;
import static org.junit.Assert.fail;

/** The TV copy of the watch progress: merge rules, the pending queue, the sync round and the send policy. */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotFilmProgressSyncTest {
    private static final long MINUTE = 60_000;
    private static final long NOW = 1_000_000_000L;
    private static final String FILM = "tt0120737";
    private static final String SHOW_EPISODE = "tt0903747:3:7";
    /** A TV save dated before the server's resolved row (FakeServer.SERVER_NOW), as a correct clock makes it */
    private static final long BEFORE_SERVER = FakeServer.SERVER_NOW - 8_000L;

    private Context mContext;

    @Before
    public void setUp() {
        mContext = RuntimeEnvironment.application;
        clear("");
        clear("b-");
    }

    private void clear(String prefix) {
        for (String name : Arrays.asList("utubot_films_progress", "utubot_films_progress_sync", "utubot_films_dismissed",
                "utubot_films_episodes", "utubot_films_episode_times", "utubot_films_episode_names")) {
            mContext.getSharedPreferences(prefix + name, Context.MODE_PRIVATE).edit().clear().commit();
        }
    }

    /** A context whose preferences are kept under a prefix, so two TVs can share one test process */
    private Context tv(String prefix) {
        return new ContextWrapper(mContext) {
            @Override
            public SharedPreferences getSharedPreferences(String name, int mode) {
                return super.getSharedPreferences(prefix + name, mode);
            }
        };
    }

    /** A server that keeps the newest copy of each id with a seq, and pages its feed */
    private static final class FakeServer implements UtubotFilmProgressSync.Source {
        /** The server's clock: a DELETE is dated by it, as the backend does */
        static final long SERVER_NOW = 10_000L;
        final List<Entry> stored = new ArrayList<>();
        final List<List<Entry>> received = new ArrayList<>();
        final List<String> deleted = new ArrayList<>();
        final List<UtubotProgressConflicts.Conflict> conflicts = new ArrayList<>();
        String conflictMode = "ask";
        String ruleMode = "ask";
        long seq;
        int pageSize = 200;
        String refuseId;
        Runnable duringPut;
        Runnable duringResolve;
        final List<String> calls = new ArrayList<>();
        IOException failure;
        IOException resolveFailure;

        @Override
        public void delete(String id) throws IOException {
            if (failure != null) {
                throw failure;
            }

            deleted.add(id);
            Entry current = find(id);

            stored.remove(current);
            seq++;
            long removedAt = Math.max(SERVER_NOW, current == null ? 0 : current.updatedAt);
            stored.add(current == null ? new Entry(id, "", id, "", "", 0, 0, 0, 0, removedAt, "", true, seq)
                    : new Entry(id, current.type, current.titleId, current.name, current.poster, current.season, current.episode, 0,
                    current.durationMs, removedAt, current.device, true, seq));
        }

        @Override
        public List<UtubotProgressConflicts.Conflict> put(List<Entry> items) throws IOException {
            if (failure != null) {
                throw failure;
            }

            StringBuilder ids = new StringBuilder("put");

            for (Entry item : items) {
                ids.append(' ').append(item.id);
            }

            calls.add(ids.toString());

            if (duringPut != null) {
                Runnable hook = duringPut;
                duringPut = null;
                hook.run();
            }

            for (Entry item : items) {
                if (item.id.equals(refuseId)) {
                    throw new Refused("the server returned HTTP 400");
                }
            }

            received.add(new ArrayList<>(items));
            List<UtubotProgressConflicts.Conflict> parked = new ArrayList<>();

            for (Entry item : items) {
                Entry current = find(item.id);

                if (current != null && (item.updatedAt < current.updatedAt
                        || (item.updatedAt == current.updatedAt && item.positionMs <= current.positionMs))) {
                    continue;
                }

                if (current != null && item.baseUpdatedAt > 0 && current.updatedAt > item.baseUpdatedAt && conflictMode.equals("ask")
                        && differs(item, current)) {
                    UtubotProgressConflicts.Conflict conflict = new UtubotProgressConflicts.Conflict(item.id, item, current, SERVER_NOW);
                    parked.add(conflict);
                    dropConflict(item.id);
                    conflicts.add(conflict);
                    continue;
                }

                stored.remove(current);
                seq++;
                stored.add(new Entry(item.id, item.type, item.titleId, item.name, item.poster, item.season, item.episode, item.positionMs,
                        item.durationMs, item.updatedAt, item.device, item.removed, seq));
            }

            return parked;
        }

        private static boolean differs(Entry a, Entry b) {
            return Math.abs(a.positionMs - b.positionMs) >= MINUTE && Math.min(a.positionMs, b.positionMs) >= UtubotFilmsProgress.MIN_RESUME_MS;
        }

        @Override
        public List<UtubotProgressConflicts.Conflict> conflicts() {
            return new ArrayList<>(conflicts);
        }

        @Override
        public Entry resolve(String id, String choice) throws IOException {
            calls.add("resolve " + id);

            if (duringResolve != null) {
                Runnable hook = duringResolve;
                duringResolve = null;
                hook.run();
            }

            if (resolveFailure != null) {
                IOException failed = resolveFailure;
                resolveFailure = null;
                throw failed;
            }

            UtubotProgressConflicts.Conflict open = null;

            for (UtubotProgressConflicts.Conflict conflict : conflicts) {
                if (conflict.id.equals(id)) {
                    open = conflict;
                }
            }

            if (open == null) {
                return find(id);
            }

            dropConflict(id);
            Entry winner = UtubotProgressConflicts.furthest(UtubotProgressConflicts.furthest(open.mine, open.theirs), find(id));

            if (choice.equals("mine")) {
                winner = open.mine;
            } else if (choice.equals("theirs")) {
                winner = open.theirs;
            }

            stored.remove(find(id));
            seq++;
            Entry row = new Entry(id, winner.type, winner.titleId, winner.name, winner.poster, winner.season, winner.episode, winner.positionMs,
                    winner.durationMs, SERVER_NOW, "resolved", false, seq);
            stored.add(row);

            return row;
        }

        @Override
        public String conflictMode() throws IOException {
            if (failure != null) {
                throw failure;
            }

            return ruleMode;
        }

        @Override
        public Feed progress(long since) throws IOException {
            if (failure != null) {
                throw failure;
            }

            List<Entry> changes = new ArrayList<>();

            for (Entry entry : stored) {
                if (entry.seq > since) {
                    changes.add(entry);
                }
            }

            Collections.sort(changes, (a, b) -> Long.compare(a.seq, b.seq));
            boolean more = changes.size() > pageSize;
            List<Entry> page = more ? changes.subList(0, pageSize) : changes;

            return new Feed(seq, more, new ArrayList<>(page));
        }

        /** One open conflict per id, as the server keeps it: a new parking replaces the older one */
        private void dropConflict(String id) {
            for (int i = conflicts.size() - 1; i >= 0; i--) {
                if (conflicts.get(i).id.equals(id)) {
                    conflicts.remove(i);
                }
            }
        }

        Entry find(String id) {
            for (Entry entry : stored) {
                if (entry.id.equals(id)) {
                    return entry;
                }
            }

            return null;
        }
    }

    private static Entry remote(String id, long positionMs, long updatedAt, String device) {
        return new Entry(id, "movie", id, "Name", "", 0, 0, positionMs, 100 * MINUTE, updatedAt, device, false, 0);
    }

    @Test
    public void aNewerRemoteCopyWinsAnOlderOneIsIgnored() {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        store.save(FILM, "movie", FILM, "Name", "", 0, 0, 10 * MINUTE, 100 * MINUTE, 100);

        assertTrue(store.merge(remote(FILM, 30 * MINUTE, 200, "Den")));
        assertEquals(30 * MINUTE, store.get(FILM).positionMs);
        assertEquals("Den", store.get(FILM).device);

        assertFalse(store.merge(remote(FILM, 5 * MINUTE, 150, "Hall")));
        assertEquals(30 * MINUTE, store.get(FILM).positionMs);
    }

    @Test
    public void anEqualTimeKeepsTheLargerPosition() {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        store.merge(remote(FILM, 30 * MINUTE, 200, "Den"));

        assertFalse(store.merge(remote(FILM, 20 * MINUTE, 200, "Hall")));
        assertEquals(30 * MINUTE, store.get(FILM).positionMs);
        assertTrue(store.merge(remote(FILM, 40 * MINUTE, 200, "Hall")));
        assertEquals(40 * MINUTE, store.get(FILM).positionMs);
    }

    @Test
    public void aNewerRemovalDropsTheLocalTitleAndAnOlderOneLoses() {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        store.save(FILM, "movie", FILM, "Name", "", 0, 0, 10 * MINUTE, 100 * MINUTE, 100);

        assertFalse("an older removal loses", store.merge(new Entry(FILM, "movie", FILM, "", "", 0, 0, 0, 0, 50, "", true, 0)));
        assertEquals(10 * MINUTE, store.get(FILM).positionMs);
        assertEquals(1, store.continueRow(NOW).size());

        assertTrue(store.merge(new Entry(FILM, "movie", FILM, "", "", 0, 0, 0, 0, 300, "", true, 0)));
        assertTrue(store.get(FILM).removed);
        assertTrue("a removal leaves the continue row", store.continueRow(NOW).isEmpty());
    }

    @Test
    public void aRemoteRemovalAtAnEqualTimeReplacesTheLargerLocalPosition() {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        store.save(FILM, "movie", FILM, "Name", "", 0, 0, 30 * MINUTE, 100 * MINUTE, 200);

        assertTrue("a removal at the stored time is accepted, not blocked by its larger position",
                store.merge(new Entry(FILM, "movie", FILM, "", "", 0, 0, 0, 0, 200, "", true, 0)));
        assertTrue(store.get(FILM).removed);
        assertTrue(store.continueRow(NOW).isEmpty());
    }

    @Test
    public void aServerEpisodeDismissalAtTheEpisodeTimeHidesTheTitle() {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        store.save(SHOW_EPISODE, "series", "tt0903747", "Show", "", 3, 7, 44 * MINUTE, 45 * MINUTE, 200);

        assertTrue(store.merge(new Entry("tt0903747", "series", "tt0903747", "Show", "", 0, 0, 0, 0, 200, "", true, 0)));
        assertEquals("the episode keeps its position", 44 * MINUTE, store.get(SHOW_EPISODE).positionMs);
        assertTrue("a dismissal dated at the episode's time hides the title", store.continueRow(NOW).isEmpty());
    }

    @Test
    public void aRemoteTitleRemovalMergesNewestWinsAndKeepsFinishedMarks() {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        store.save(SHOW_EPISODE, "series", "tt0903747", "Show", "", 3, 7, 44 * MINUTE, 45 * MINUTE, 100);
        store.save("tt0903747:3:8", "series", "tt0903747", "Show", "", 3, 8, 10 * MINUTE, 45 * MINUTE, 100);
        store.clearPending(Arrays.asList(SHOW_EPISODE, "tt0903747:3:8"), 100);

        assertTrue(store.merge(new Entry("tt0903747", "series", "tt0903747", "Show", "", 0, 0, 0, 0, 300, "Den", true, 0)));
        assertFalse("an older title removal loses", store.merge(new Entry("tt0903747", "series", "tt0903747", "Show", "", 0, 0, 0, 0, 50, "Den", true, 0)));
        assertTrue(store.merge(new Entry("tt0903747:3:8", "series", "tt0903747", "Show", "", 3, 8, 0, 45 * MINUTE, 300, "Den", true, 0)));

        assertTrue("a finished episode keeps its mark after a pull of someone's removal", store.isWatched(SHOW_EPISODE));
        assertFalse(store.get(SHOW_EPISODE).removed);
        assertTrue(store.continueRow(NOW).isEmpty());
        assertTrue("a merged removal is not queued", store.pending().isEmpty());
    }

    @Test
    public void aRemoteRemovalOfAFinishedEpisodeDoesNotDropItsMark() {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        store.save(SHOW_EPISODE, "series", "tt0903747", "Show", "", 3, 7, 44 * MINUTE, 45 * MINUTE, 100);

        assertFalse(store.merge(new Entry(SHOW_EPISODE, "series", "tt0903747", "Show", "", 3, 7, 0, 45 * MINUTE, 300, "Den", true, 0)));
        assertTrue(store.isWatched(SHOW_EPISODE));
    }

    @Test
    public void aMergeNeverQueuesAndALocalChangeDoes() {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        store.merge(remote(FILM, 30 * MINUTE, 200, "Den"));
        assertTrue(store.pending().isEmpty());

        store.save(SHOW_EPISODE, "series", "tt0903747", "Show", "", 3, 7, 5 * MINUTE, 45 * MINUTE, 300);
        assertEquals(1, store.pending().size());
        assertEquals(SHOW_EPISODE, store.pending().get(0).id);
    }

    @Test
    public void aLaterChangeStaysPendingAfterAnEarlierOneWasCleared() {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        store.save(FILM, "movie", FILM, "Name", "", 0, 0, 10 * MINUTE, 100 * MINUTE, 100);
        store.clearPending(Collections.singletonList(FILM), 100);
        assertTrue(store.pending().isEmpty());

        store.save(FILM, "movie", FILM, "Name", "", 0, 0, 20 * MINUTE, 100 * MINUTE, 200);
        store.clearPending(Collections.singletonList(FILM), 100);

        assertEquals("an id changed after it was sent stays pending", 1, store.pending().size());
        assertEquals(20 * MINUTE, store.pending().get(0).positionMs);
    }

    @Test
    public void aRemovalIsKeptPendingAndSentWithPositionZero() {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        store.save(FILM, "movie", FILM, "Name", "", 0, 0, 10 * MINUTE, 100 * MINUTE, 100);
        store.removeFromContinue(FILM, 200);

        assertEquals("a film's id is its title id: one queued removal", 1, store.pending().size());
        Entry pending = store.get(FILM);
        assertTrue(pending.removed);
        assertEquals(0, pending.positionMs);
        assertEquals(200, pending.updatedAt);
    }

    @Test
    public void aSeriesRemovalQueuesOnlyTheTitleAndKeepsEpisodePositions() {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        store.save(SHOW_EPISODE, "series", "tt0903747", "Show", "", 3, 7, 44 * MINUTE, 45 * MINUTE, 100);
        store.clearPending(Collections.singletonList(SHOW_EPISODE), 100);
        store.save("tt0903747:3:8", "series", "tt0903747", "Show", "", 3, 8, 5 * MINUTE, 45 * MINUTE, 110);
        store.clearPending(Collections.singletonList("tt0903747:3:8"), 110);
        store.removeFromContinue("tt0903747", 200);

        List<String> ids = new ArrayList<>();
        for (Entry entry : store.pending()) {
            ids.add(entry.id);
        }

        assertEquals(Collections.singletonList("tt0903747"), ids);
        assertTrue(store.isWatched(SHOW_EPISODE));
        assertFalse(store.get(SHOW_EPISODE).removed);
        assertFalse("the unfinished episode keeps its position", store.get("tt0903747:3:8").removed);
        assertEquals(5 * MINUTE, store.get("tt0903747:3:8").positionMs);
    }

    @Test
    public void aRemovalIsSentAsADeleteAndNotAsAPut() throws IOException {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        store.save(FILM, "movie", FILM, "Name", "", 0, 0, 10 * MINUTE, 100 * MINUTE, 100);
        FakeServer server = new FakeServer();
        UtubotFilmProgressSync.sync(store, server, "TV");

        store.removeFromContinue(FILM, 300);
        server.received.clear();
        UtubotFilmProgressSync.sync(store, server, "TV");

        assertEquals(Collections.singletonList(FILM), server.deleted);
        assertTrue("a removal is not put again", server.received.isEmpty());
        assertTrue(store.pending().isEmpty());
        assertTrue(store.get(FILM).removed);
        assertTrue(server.find(FILM).removed);
    }

    @Test
    public void aRemovalLeftOnTheQueueAfterAFailureIsSentNextTime() throws IOException {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        store.save(FILM, "movie", FILM, "Name", "", 0, 0, 10 * MINUTE, 100 * MINUTE, 100);
        FakeServer server = new FakeServer();
        UtubotFilmProgressSync.sync(store, server, "TV");
        store.removeFromContinue(FILM, 300);
        server.failure = new IOException("The backend could not be reached (IOException)");

        try {
            UtubotFilmProgressSync.sync(store, server, "TV");
            fail("a failed round says so");
        } catch (IOException expected) {
            // stays queued
        }

        assertEquals(1, store.pending().size());
        server.failure = null;
        UtubotFilmProgressSync.sync(store, server, "TV");

        assertEquals(Collections.singletonList(FILM), server.deleted);
        assertTrue(store.pending().isEmpty());
    }

    @Test
    public void anUnsentWriteKeepsTheBaseOfTheServerCopyItReplaced() throws IOException {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        FakeServer server = new FakeServer();
        server.conflictMode = "ask";
        server.stored.add(new Entry(FILM, "movie", FILM, "Name", "", 0, 0, 10 * MINUTE, 100 * MINUTE, 1000, "Hall", false, 1));
        server.seq = 1;
        store.merge(server.find(FILM));
        store.setSeq(1);

        store.save(FILM, "movie", FILM, "Name", "", 0, 0, 11 * MINUTE, 100 * MINUTE, 1900);
        store.save(FILM, "movie", FILM, "Name", "", 0, 0, 12 * MINUTE, 100 * MINUTE, 2000);
        server.stored.remove(server.find(FILM));
        server.stored.add(new Entry(FILM, "movie", FILM, "Name", "", 0, 0, 30 * MINUTE, 100 * MINUTE, 1500, "Hall", false, 2));
        server.seq = 2;

        UtubotFilmProgressSync.sync(store, server, "Den");

        assertEquals(1000, server.received.get(server.received.size() - 1).get(0).baseUpdatedAt);
        assertEquals(1, store.conflicts().pending().size());
        assertEquals(30 * MINUTE, store.conflicts().get(FILM).theirs.positionMs);
    }

    @Test
    public void aBaseIsOnlyMovedByAServerValueNewerThanIt() {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        store.merge(remote(FILM, 10 * MINUTE, 1000, "Hall"));
        store.save(FILM, "movie", FILM, "Name", "", 0, 0, 12 * MINUTE, 100 * MINUTE, 2000);
        store.merge(remote(FILM, 5 * MINUTE, 500, "Hall"));

        assertEquals(1000, store.baseOf(FILM));
    }

    @Test
    public void theAccountsRuleIsReadFromTheServerAndKeptOnThisTv() {
        FakeServer server = new FakeServer();
        server.ruleMode = "furthest";
        UtubotSettings settings = UtubotSettings.instance(mContext);
        settings.setFilmsProgressConflict("ask");

        UtubotFilmProgressSync.mirrorConflictMode(settings, server);

        assertEquals("furthest", settings.getFilmsProgressConflict());
    }

    @Test
    public void aFailedRuleReadKeepsThisTvsCopy() throws IOException {
        FakeServer server = new FakeServer();
        server.failure = new IOException("offline");
        UtubotSettings settings = UtubotSettings.instance(mContext);
        settings.setFilmsProgressConflict("newest");

        UtubotFilmProgressSync.mirrorConflictMode(settings, server);

        assertEquals("newest", settings.getFilmsProgressConflict());
    }

    @Test
    public void aRoundPushesThenPullsAndRemembersTheCursor() throws IOException {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        store.save(FILM, "movie", FILM, "Name", "", 0, 0, 10 * MINUTE, 100 * MINUTE, 100);
        FakeServer server = new FakeServer();
        server.stored.add(new Entry("tt0068646", "movie", "tt0068646", "Godfather", "", 0, 0, 50 * MINUTE, 170 * MINUTE, 90, "Hall", false, 4));
        server.seq = 4;

        assertTrue(UtubotFilmProgressSync.sync(store, server, "Living room"));

        assertEquals(1, server.received.size());
        assertEquals("Living room", server.received.get(0).get(0).device);
        assertTrue(store.pending().isEmpty());
        assertEquals(50 * MINUTE, store.get("tt0068646").positionMs);
        assertEquals(server.seq, store.seq());
        assertFalse("nothing new after the cursor", UtubotFilmProgressSync.sync(store, server, "Living room"));
    }

    @Test
    public void aFeedWithMorePagesUntilItIsDone() throws IOException {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        FakeServer server = new FakeServer();
        server.pageSize = 2;

        for (int i = 1; i <= 5; i++) {
            server.stored.add(new Entry("tt000000" + i, "movie", "tt000000" + i, "N", "", 0, 0, MINUTE, 10 * MINUTE, i, "", false, i));
        }

        server.seq = 5;
        assertTrue(UtubotFilmProgressSync.sync(store, server, "TV"));

        assertEquals(5, store.continueRow(NOW).size());
        assertEquals(5, store.seq());
    }

    @Test
    public void aRefusedBatchIsDroppedAndOnlyThatBatch() throws IOException {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);

        for (int i = 0; i < 51; i++) {
            String id = String.format("tt%07d", i + 1);
            store.save(id, "movie", id, "N", "", 0, 0, MINUTE, 10 * MINUTE, 100 + i);
        }

        FakeServer server = new FakeServer();
        server.refuseId = "tt0000001";
        UtubotFilmProgressSync.sync(store, server, "TV");

        assertEquals("the refused batch of 50 is gone, the second batch was sent", 1, server.received.size());
        assertEquals(1, server.received.get(0).size());
        assertEquals("tt0000051", server.received.get(0).get(0).id);
        assertTrue(store.pending().isEmpty());
    }

    @Test
    public void aFailureToReachTheServerKeepsThePendingPositions() throws IOException {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        store.save(FILM, "movie", FILM, "Name", "", 0, 0, 10 * MINUTE, 100 * MINUTE, 100);
        FakeServer server = new FakeServer();
        server.failure = new IOException("The backend could not be reached (IOException)");

        try {
            UtubotFilmProgressSync.sync(store, server, "TV");
            fail("a failed round says so");
        } catch (IOException expected) {
            // stays queued
        }

        assertEquals(1, store.pending().size());

        server.failure = null;
        UtubotFilmProgressSync.sync(store, server, "TV");

        assertTrue(store.pending().isEmpty());
        assertEquals(1, server.received.size());
    }

    @Test
    public void twoTvsSeeEachOthersPositionsThroughTheServer() throws IOException {
        Context aContext = tv("");
        Context bContext = tv("b-");
        UtubotFilmsProgress a = new UtubotFilmsProgress(aContext);
        UtubotFilmsProgress b = new UtubotFilmsProgress(bContext);
        FakeServer server = new FakeServer();

        a.save(FILM, "movie", FILM, "Name", "", 0, 0, 10 * MINUTE, 100 * MINUTE, 100);
        UtubotFilmProgressSync.sync(a, server, "A");
        UtubotFilmProgressSync.sync(b, server, "B");
        assertEquals(10 * MINUTE, b.get(FILM).positionMs);

        b.save(FILM, "movie", FILM, "Name", "", 0, 0, 25 * MINUTE, 100 * MINUTE, 200);
        UtubotFilmProgressSync.sync(b, server, "B");
        UtubotFilmProgressSync.sync(a, server, "A");

        assertEquals(25 * MINUTE, a.get(FILM).positionMs);
        assertEquals("B", a.get(FILM).device);
    }

    @Test
    public void anOldStoredTextWithoutDeviceOrRemovalStillParses() {
        mContext.getSharedPreferences("utubot_films_progress", Context.MODE_PRIVATE).edit()
                .putString(FILM, "{\"type\":\"movie\",\"titleId\":\"" + FILM + "\",\"name\":\"Name\",\"poster\":\"\",\"season\":0,"
                        + "\"episode\":0,\"position\":600000,\"duration\":6000000,\"updated\":100}").commit();

        Entry entry = new UtubotFilmsProgress(mContext).get(FILM);

        assertEquals(600000, entry.positionMs);
        assertEquals("", entry.device);
        assertFalse(entry.removed);
        assertNull(new UtubotFilmsProgress(mContext).get("tt9999999"));
    }

    @Test
    public void theSendPolicyTicksWhilePlayingAndSendsOtherReasonsAtOnce() {
        UtubotProgressSendPolicy policy = new UtubotProgressSendPolicy();

        assertTrue(policy.sendNow(0, UtubotProgressSendPolicy.Reason.PLAYING));
        assertFalse("playing twice in 5 s is sent once", policy.sendNow(5_000, UtubotProgressSendPolicy.Reason.PLAYING));
        assertTrue(policy.sendNow(5_000, UtubotProgressSendPolicy.Reason.PAUSED));
        assertTrue(policy.sendNow(6_000, UtubotProgressSendPolicy.Reason.STOPPED));
        assertTrue(policy.sendNow(7_000, UtubotProgressSendPolicy.Reason.FINISHED));
        assertTrue(policy.sendNow(7_100, UtubotProgressSendPolicy.Reason.EXIT));
        assertTrue("20 s after the last send, playing is due again", policy.sendNow(27_100, UtubotProgressSendPolicy.Reason.PLAYING));
    }

    @Test
    public void theResumeLabelNamesTheOtherDeviceAndOnlyThat() {
        Entry other = new Entry(FILM, "movie", FILM, "Name", "", 0, 0, 12 * MINUTE + 34_000, 100 * MINUTE, 100, "Den", false, 0);
        Entry here = new Entry(FILM, "movie", FILM, "Name", "", 0, 0, 12 * MINUTE + 34_000, 100 * MINUTE, 100, "Living room", false, 0);
        Entry tooShort = new Entry(FILM, "movie", FILM, "Name", "", 0, 0, 5_000, 100 * MINUTE, 100, "Den", false, 0);

        assertEquals("Resumed from Den at 12:34", UtubotFilmsProgress.resumedFrom(other, "Living room"));
        assertEquals("", UtubotFilmsProgress.resumedFrom(here, "Living room"));
        assertEquals("nothing to resume from, no label", "", UtubotFilmsProgress.resumedFrom(tooShort, "Living room"));
        assertEquals("", UtubotFilmsProgress.resumedFrom(null, "Living room"));
        assertEquals("an unknown device gives no label", "", UtubotFilmsProgress.resumedFrom(
                new Entry(FILM, "movie", FILM, "Name", "", 0, 0, 12 * MINUTE, 100 * MINUTE, 100, "", false, 0), "Living room"));
    }

    @Test
    public void aRemovalOnOneTvLeavesTheOtherTvsRowAndKeepsItsFinishedMarks() throws IOException {
        Context aContext = tv("");
        Context bContext = tv("b-");
        UtubotFilmsProgress a = new UtubotFilmsProgress(aContext);
        UtubotFilmsProgress b = new UtubotFilmsProgress(bContext);
        a.rememberEpisodes("tt0903747", Arrays.asList(new UtubotFilmsCatalog.Episode(3, 7, "Seven"), new UtubotFilmsCatalog.Episode(3, 8, "Eight")));
        b.rememberEpisodes("tt0903747", Arrays.asList(new UtubotFilmsCatalog.Episode(3, 7, "Seven"), new UtubotFilmsCatalog.Episode(3, 8, "Eight")));
        FakeServer server = new FakeServer();

        a.save(SHOW_EPISODE, "series", "tt0903747", "Show", "", 3, 7, 44 * MINUTE, 45 * MINUTE, 100);
        a.save("tt0903747:3:8", "series", "tt0903747", "Show", "", 3, 8, 10 * MINUTE, 45 * MINUTE, 110);
        UtubotFilmProgressSync.sync(a, server, "A");
        UtubotFilmProgressSync.sync(b, server, "B");
        assertEquals(1, b.continueRow(NOW).size());
        assertTrue(b.isWatched(SHOW_EPISODE));

        a.removeFromContinue("tt0903747", 200);
        UtubotFilmProgressSync.sync(a, server, "A");
        UtubotFilmProgressSync.sync(b, server, "B");

        assertTrue("B's Continue row no longer shows the series", b.continueRow(NOW).isEmpty());
        assertTrue("B's checkmark survives the removal", b.isWatched(SHOW_EPISODE));
        assertTrue(a.isWatched(SHOW_EPISODE));
        assertTrue(server.find("tt0903747").removed);
    }

    @Test
    public void aTitleWatchedOnAnotherTvAppearsInContinueWatchingAfterOnePull() throws IOException {
        Context aContext = tv("");
        Context bContext = tv("b-");
        UtubotFilmsProgress a = new UtubotFilmsProgress(aContext);
        UtubotFilmsProgress b = new UtubotFilmsProgress(bContext);
        FakeServer server = new FakeServer();

        a.save(FILM, "movie", FILM, "Name", "", 0, 0, 40 * MINUTE, 100 * MINUTE, 500);
        UtubotFilmProgressSync.sync(a, server, "A");
        assertTrue(b.continueRow(NOW).isEmpty());

        UtubotFilmProgressSync.sync(b, server, "B");

        assertEquals(1, b.continueRow(NOW).size());
        assertEquals(40 * MINUTE, b.get(FILM).positionMs);
        assertEquals("A", b.get(FILM).device);
    }

    @Test
    public void aShortPositionIsNotSentAndLeavesTheQueue() throws IOException {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        FakeServer server = new FakeServer();
        store.save("tt0000001", "movie", "tt0000001", "N", "", 0, 0, 3_000, 100 * MINUTE, 100);
        store.save("tt0000002", "movie", "tt0000002", "N", "", 0, 0, 0, 100 * MINUTE, 100);
        store.save("tt0000003", "movie", "tt0000003", "N", "", 0, 0, 29_999, 100 * MINUTE, 100);
        store.save("tt0000004", "movie", "tt0000004", "N", "", 0, 0, 30_000, 100 * MINUTE, 100);

        UtubotFilmProgressSync.sync(store, server, "TV");

        List<String> sent = new ArrayList<>();
        for (List<Entry> batch : server.received) {
            for (Entry entry : batch) {
                sent.add(entry.id);
            }
        }

        assertEquals("only the position of 30 s and more is sent", Collections.singletonList("tt0000004"), sent);
        assertTrue("the short ones are dropped from the queue", store.pending().isEmpty());
    }

    @Test
    public void aShortStartDoesNotOverwriteTheServersPosition() throws IOException {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        FakeServer server = new FakeServer();
        server.stored.add(new Entry(FILM, "movie", FILM, "Name", "", 0, 0, 40 * MINUTE, 100 * MINUTE, 100, "Den", false, 4));
        server.seq = 4;
        UtubotFilmProgressSync.sync(store, server, "TV");

        store.save(FILM, "movie", FILM, "Name", "", 0, 0, 3_000, 100 * MINUTE, 300);
        UtubotFilmProgressSync.sync(store, server, "TV");

        assertTrue("nothing sent for the 3 s start", server.received.isEmpty());
        assertEquals(40 * MINUTE, server.find(FILM).positionMs);
    }

    @Test
    public void aWatchedMarkIsSentWhateverItsPosition() throws IOException {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        FakeServer server = new FakeServer();
        store.markWatched(FILM, "movie", "Name", "", 300);

        UtubotFilmProgressSync.sync(store, server, "TV");

        assertEquals(1, server.received.size());
        assertEquals(1, server.received.get(0).size());
        assertEquals(1, server.received.get(0).get(0).positionMs);
        assertEquals(1, server.received.get(0).get(0).durationMs);
        assertTrue(server.find(FILM).isWatched());
    }

    @Test
    public void aRemovalIsSentWhateverTheStoredPosition() throws IOException {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        FakeServer server = new FakeServer();
        store.save(FILM, "movie", FILM, "Name", "", 0, 0, 3_000, 100 * MINUTE, 100);
        store.removeFromContinue(FILM, 300);

        UtubotFilmProgressSync.sync(store, server, "TV");

        assertEquals(Collections.singletonList(FILM), server.deleted);
        assertTrue(store.pending().isEmpty());
    }

    @Test
    public void theDeviceLabelIsTheModelAndFourCharactersOfTheTokenHash() {
        String a = UtubotFilmProgressSync.deviceLabel("Shield", "utb_token_one");
        String b = UtubotFilmProgressSync.deviceLabel("Shield", "utb_token_two");

        assertTrue(a.matches("Shield \\([0-9a-f]{4}\\)"));
        assertTrue(b.matches("Shield \\([0-9a-f]{4}\\)"));
        assertFalse("two TVs of one model get different labels", a.equals(b));
        assertFalse(a.contains("utb_token_one"));
        assertEquals(a, UtubotFilmProgressSync.deviceLabel("Shield", "utb_token_one"));
    }

    @Test
    public void twoTvsOfTheSameModelShowWhichOneStoppedThePosition() throws IOException {
        Context aContext = tv("");
        Context bContext = tv("b-");
        UtubotFilmsProgress a = new UtubotFilmsProgress(aContext);
        UtubotFilmsProgress b = new UtubotFilmsProgress(bContext);
        FakeServer server = new FakeServer();
        String labelA = UtubotFilmProgressSync.deviceLabel("Shield", "utb_token_one");
        String labelB = UtubotFilmProgressSync.deviceLabel("Shield", "utb_token_two");

        a.save(FILM, "movie", FILM, "Name", "", 0, 0, 12 * MINUTE + 34_000, 100 * MINUTE, 100);
        UtubotFilmProgressSync.sync(a, server, labelA);
        UtubotFilmProgressSync.sync(b, server, labelB);

        assertEquals("Resumed from " + labelA + " at 12:34", UtubotFilmsProgress.resumedFrom(b.get(FILM), labelB));
        assertEquals("", UtubotFilmsProgress.resumedFrom(a.get(FILM), labelA));
    }

    private static List<String> ids(List<Entry> entries) {
        List<String> ids = new ArrayList<>();

        for (Entry entry : entries) {
            ids.add(entry.id);
        }

        Collections.sort(ids);

        return ids;
    }

    @Test
    public void theOldDismissalsMigrateOnceToTitleRemovals() throws IOException {
        Context context = tv("m-");
        clear("m-");
        context.getSharedPreferences("utubot_films_dismissed", Context.MODE_PRIVATE).edit()
                .putLong("tt0120737", 500).putLong("tt0068646", 600).commit();
        context.getSharedPreferences("utubot_films_progress", Context.MODE_PRIVATE).edit()
                .putString("tt0068646", "{\"type\":\"movie\",\"titleId\":\"tt0068646\",\"name\":\"Godfather\",\"poster\":\"\","
                        + "\"season\":0,\"episode\":0,\"position\":3000000,\"duration\":6000000,\"updated\":900,\"removed\":false}")
                .commit();
        UtubotFilmsProgress store = new UtubotFilmsProgress(context);

        assertTrue("the old removal hides the title", store.get("tt0120737").removed);
        assertEquals(500, store.get("tt0120737").updatedAt);
        assertFalse("newer progress beats an old removal", store.get("tt0068646").removed);
        assertEquals(Collections.singletonList("tt0120737"), ids(store.pending()));
        assertTrue(context.getSharedPreferences("utubot_films_dismissed", Context.MODE_PRIVATE).getAll().isEmpty());

        FakeServer server = new FakeServer();
        UtubotFilmProgressSync.sync(store, server, "TV");
        assertEquals(Collections.singletonList("tt0120737"), server.deleted);

        context.getSharedPreferences("utubot_films_dismissed", Context.MODE_PRIVATE).edit().putLong("tt0000009", 700).commit();
        assertNull("the migration runs once", new UtubotFilmsProgress(context).get("tt0000009"));
    }

    private void dismiss(Context context, String id, long at) {
        context.getSharedPreferences("utubot_films_dismissed", Context.MODE_PRIVATE).edit().putLong(id, at).commit();
    }

    @Test
    public void anOldDismissalIsNotSentWhenTheSeriesWasWatchedAgainAfterIt() throws IOException {
        Context context = tv("m-");
        clear("m-");
        dismiss(context, "tt0903747", 500);
        context.getSharedPreferences("utubot_films_progress", Context.MODE_PRIVATE).edit()
                .putString("tt0903747:3:7", "{\"type\":\"series\",\"titleId\":\"tt0903747\",\"name\":\"Show\",\"poster\":\"\","
                        + "\"season\":3,\"episode\":7,\"position\":2400000,\"duration\":2700000,\"updated\":900,\"removed\":false}")
                .commit();
        UtubotFilmsProgress store = new UtubotFilmsProgress(context);
        FakeServer server = new FakeServer();

        UtubotFilmProgressSync.sync(store, server, "TV");

        assertTrue("the old removal is not sent", server.deleted.isEmpty());
        assertEquals(1, store.continueRow(NOW).size());
        assertFalse(store.get("tt0903747") != null && store.get("tt0903747").removed);
    }

    @Test
    public void anOldDismissalIsNotSentWhenAnotherTvHasANewerPosition() throws IOException {
        Context context = tv("m-");
        clear("m-");
        dismiss(context, FILM, 500);
        UtubotFilmsProgress store = new UtubotFilmsProgress(context);
        FakeServer server = new FakeServer();
        server.stored.add(new Entry(FILM, "movie", FILM, "Name", "", 0, 0, 40 * MINUTE, 100 * MINUTE, 900, "Den", false, 4));
        server.seq = 4;

        UtubotFilmProgressSync.sync(store, server, "TV");

        assertTrue("the old removal is not sent", server.deleted.isEmpty());
        assertFalse(server.find(FILM).removed);
        assertEquals(40 * MINUTE, server.find(FILM).positionMs);
        assertEquals(40 * MINUTE, store.get(FILM).positionMs);
        assertEquals(1, store.continueRow(NOW).size());
    }

    @Test
    public void anOldDismissalWithNothingNewerIsSentAndTheTitleStaysHidden() throws IOException {
        Context context = tv("m-");
        clear("m-");
        dismiss(context, FILM, 500);
        UtubotFilmsProgress store = new UtubotFilmsProgress(context);
        FakeServer server = new FakeServer();

        UtubotFilmProgressSync.sync(store, server, "TV");

        assertEquals(Collections.singletonList(FILM), server.deleted);
        assertTrue(server.find(FILM).removed);
        assertTrue(store.continueRow(NOW).isEmpty());
        assertTrue(store.pending().isEmpty());
    }

    @Test
    public void anOrdinaryRemovalInTheSameRoundIsSentWithoutWaitingForTheCheck() throws IOException {
        Context context = tv("m-");
        clear("m-");
        dismiss(context, FILM, 500);
        UtubotFilmsProgress store = new UtubotFilmsProgress(context);
        store.save("tt0068646", "movie", "tt0068646", "Godfather", "", 0, 0, 10 * MINUTE, 170 * MINUTE, 600);
        store.clearPending(Collections.singletonList("tt0068646"), 600);
        FakeServer server = new FakeServer();
        server.stored.add(new Entry(FILM, "movie", FILM, "Name", "", 0, 0, 40 * MINUTE, 100 * MINUTE, 900, "Den", false, 4));
        server.seq = 4;
        store.removeFromContinue("tt0068646", 700);

        UtubotFilmProgressSync.sync(store, server, "TV");

        assertEquals(Collections.singletonList("tt0068646"), server.deleted);
        assertTrue(server.find("tt0068646").removed);
    }

    @Test
    public void aMigratedRemovalIsFlaggedOnlyUntilItIsSent() throws IOException {
        Context context = tv("m-");
        clear("m-");
        dismiss(context, FILM, 500);
        UtubotFilmsProgress store = new UtubotFilmsProgress(context);

        assertTrue(store.isMigrated(FILM));
        store.removeFromContinue(FILM, 800);
        assertFalse("an ordinary removal is not flagged", store.isMigrated(FILM));
    }

    @Test
    public void aShortRemovalAtExactlyTheResumeFloorIsQueued() {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        store.save(FILM, "movie", FILM, "Name", "", 0, 0, 30_000, 100 * MINUTE, 100);
        store.clearPending(Collections.singletonList(FILM), 100);

        store.removeFromContinue(FILM, 200);

        assertEquals("the entry at 30 s gets its own removal", 1, store.pending().size());
        assertEquals(FILM, store.pending().get(0).id);
        assertTrue(store.get(FILM).removed);
    }

    @Test
    public void aRefusedBatchLeavesTheBaseWhereItWas() throws IOException {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        store.merge(remote(FILM, 10 * MINUTE, 1000, "Hall"));
        store.save(FILM, "movie", FILM, "Name", "", 0, 0, 14 * MINUTE, 100 * MINUTE, 2000);
        FakeServer server = new FakeServer();
        server.refuseId = FILM;

        UtubotFilmProgressSync.sync(store, server, "TV");

        assertEquals("a refused write moves no base to its unsent time", 1000, store.baseOf(FILM));
    }

    @Test
    public void aWriteAfterARefusedOneStillParksAgainstTheOtherTvsPosition() throws IOException {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        store.merge(remote(FILM, 10 * MINUTE, 1000, "Hall"));
        FakeServer server = new FakeServer();
        server.stored.add(new Entry(FILM, "movie", FILM, "Name", "", 0, 0, 30 * MINUTE, 100 * MINUTE, 1500, "Hall", false, 1));
        server.seq = 1;
        store.save(FILM, "movie", FILM, "Name", "", 0, 0, 14 * MINUTE, 100 * MINUTE, 2000);
        server.refuseId = FILM;
        UtubotFilmProgressSync.sync(store, server, "Den");

        server.refuseId = null;
        store.save(FILM, "movie", FILM, "Name", "", 0, 0, 14 * MINUTE, 100 * MINUTE, 2100);
        UtubotFilmProgressSync.sync(store, server, "Den");

        assertEquals("the other TV's 30 min is not replaced", 30 * MINUTE, server.find(FILM).positionMs);
        assertEquals(1, store.conflicts().pending().size());
    }

    /** The wire shape of a row, as the server's reply carries it (the fields the client reads) */
    private static JSONObject wire(Entry e) throws JSONException {
        return new JSONObject().put("id", e.id).put("title_id", e.titleId).put("type", e.type).put("name", e.name).put("poster", e.poster)
                .put("season", e.season).put("episode", e.episode).put("position_ms", e.positionMs).put("duration_ms", e.durationMs)
                .put("updated_ms", e.updatedAt).put("device", e.device).put("watched", e.isWatched()).put("removed", e.removed).put("seq", e.seq);
    }

    /** This TV holds 41:30 (written from base 1000) and the server holds 12:00 written later: the first send parks it */
    private static void parkTheFirstWrite(UtubotFilmsProgress store, FakeServer server) throws IOException {
        store.merge(remote(FILM, 41 * MINUTE, 1000, "Den"));
        store.save(FILM, "movie", FILM, "Name", "", 0, 0, 41 * MINUTE + 30_000, 100 * MINUTE, 2000);
        server.stored.add(new Entry(FILM, "movie", FILM, "Name", "", 0, 0, 12 * MINUTE, 100 * MINUTE, 1500, "Hall", false, 1));
        server.seq = 1;
        UtubotFilmProgressSync.sync(store, server, "Den");
        assertEquals("the first write is parked", 1, store.conflicts().pending().size());
        assertEquals("the server keeps its 12:00 row", 12 * MINUTE, server.find(FILM).positionMs);
    }

    @Test
    public void aWritePassingTheParkedPairIsResolvedFurthestWhenThisTvWasTheFurther() throws IOException {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        FakeServer server = new FakeServer();
        parkTheFirstWrite(store, server);

        store.save(FILM, "movie", FILM, "Name", "", 0, 0, 70 * MINUTE, 100 * MINUTE, 3000);
        UtubotFilmProgressSync.sync(store, server, "Den");

        assertTrue("the conflict is closed on the server", server.conflicts.isEmpty());
        assertTrue(store.conflicts().pending().isEmpty());
        assertEquals("the server ends at 70:00", 70 * MINUTE, server.find(FILM).positionMs);
        assertEquals(70 * MINUTE, store.get(FILM).positionMs);
    }

    @Test
    public void thisTvBehindTheOtherTvsPairEndsAtTheFurthestWithoutAConflict() throws IOException {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        FakeServer server = new FakeServer();
        store.merge(remote(FILM, 12 * MINUTE, 1000, "Den"));
        server.stored.add(new Entry(FILM, "movie", FILM, "Name", "", 0, 0, 41 * MINUTE, 100 * MINUTE, 1500, "Hall", false, 1));
        server.seq = 1;
        store.save(FILM, "movie", FILM, "Name", "", 0, 0, 41 * MINUTE + 30_000, 100 * MINUTE, 2000);
        UtubotFilmProgressSync.sync(store, server, "Den");
        assertTrue("41:30 is within a minute of 41:00: no conflict", store.conflicts().pending().isEmpty());

        store.save(FILM, "movie", FILM, "Name", "", 0, 0, 70 * MINUTE, 100 * MINUTE, 3000);
        UtubotFilmProgressSync.sync(store, server, "Den");

        assertTrue(store.conflicts().pending().isEmpty());
        assertEquals("the server ends at 70:00", 70 * MINUTE, server.find(FILM).positionMs);
    }

    @Test
    public void aWritePassingTheParkedPairIsResolvedWhenTheServerParksItAgain() throws IOException {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        FakeServer server = new FakeServer();
        store.merge(remote(FILM, 12 * MINUTE, 1000, "Den"));
        store.save(FILM, "movie", FILM, "Name", "", 0, 0, 41 * MINUTE + 30_000, 100 * MINUTE, 2000);
        server.stored.add(new Entry(FILM, "movie", FILM, "Name", "", 0, 0, 12 * MINUTE, 100 * MINUTE, 1500, "Hall", false, 1));
        server.seq = 1;
        UtubotFilmProgressSync.sync(store, server, "Den");
        assertEquals(1, store.conflicts().pending().size());
        assertEquals("the server keeps its 12:00 row", 12 * MINUTE, server.find(FILM).positionMs);

        store.save(FILM, "movie", FILM, "Name", "", 0, 0, 70 * MINUTE, 100 * MINUTE, 3000);
        UtubotFilmProgressSync.sync(store, server, "Den");

        assertTrue("the second write is parked again and then resolved", server.conflicts.isEmpty());
        assertTrue(store.conflicts().pending().isEmpty());
        assertEquals("the server ends at 70:00", 70 * MINUTE, server.find(FILM).positionMs);
        assertEquals(70 * MINUTE, store.get(FILM).positionMs);
    }

    @Test
    public void aSkipAheadBeforeTheFirstSendPassingTheParkedPairIsResolved() throws IOException {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        FakeServer server = new FakeServer();
        store.merge(remote(FILM, 12 * MINUTE, 1000, "Den"));
        server.stored.add(new Entry(FILM, "movie", FILM, "Name", "", 0, 0, 41 * MINUTE, 100 * MINUTE, 1500, "Hall", false, 1));
        server.seq = 1;
        store.save(FILM, "movie", FILM, "Name", "", 0, 0, 45 * MINUTE, 100 * MINUTE, 2000);
        UtubotFilmProgressSync.sync(store, server, "Den");
        assertEquals("45:00 is parked against 41:00", 1, store.conflicts().pending().size());
        assertEquals(41 * MINUTE, server.find(FILM).positionMs);

        store.save(FILM, "movie", FILM, "Name", "", 0, 0, 70 * MINUTE, 100 * MINUTE, 3000);
        UtubotFilmProgressSync.sync(store, server, "Den");

        assertTrue(server.conflicts.isEmpty());
        assertTrue(store.conflicts().pending().isEmpty());
        assertEquals("the server ends at 70:00", 70 * MINUTE, server.find(FILM).positionMs);
    }

    @Test
    public void aWatchedMarkWhileAConflictIsOpenWinsOverThePositions() throws IOException {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        FakeServer server = new FakeServer();
        parkTheFirstWrite(store, server);

        store.markWatched(FILM, "movie", "Name", "", 3000);
        UtubotFilmProgressSync.sync(store, server, "Den");

        assertTrue(server.conflicts.isEmpty());
        assertTrue(store.conflicts().pending().isEmpty());
        assertTrue("the server keeps the finished mark", server.find(FILM).isWatched());
        assertEquals(0, store.get(FILM).resumeMs());
    }

    /** The dialog's resolve route: answers with the fake server's row in the wire shape, {@code inFlight} runs while the request is open */
    private static TinyHttpServer resolveRoute(FakeServer server, Runnable inFlight) throws IOException {
        TinyHttpServer http = new TinyHttpServer();
        http.on("/v1/films/progress/conflicts/", request -> {
            try {
                String choice = new JSONObject(request.body).getString("choice");

                if (inFlight != null) {
                    inFlight.run();
                }

                Entry stored = server.resolve(FILM, choice);

                return new TinyHttpServer.Response(200, new JSONObject().put("ok", true).put("seq", stored.seq).put("item", wire(stored))
                        .toString());
            } catch (Exception e) {
                return new TinyHttpServer.Response(500, "{\"error\":\"" + e.getMessage() + "\"}");
            }
        });

        return http;
    }

    private void pointSettingsAt(TinyHttpServer http) {
        UtubotSettings settings = UtubotSettings.instance(mContext);
        settings.setUrl("http://127.0.0.1:" + http.getPort() + "/");
        settings.setToken("token");
    }

    /** One sync round after the resolve; returns the conflicts it parked */
    private static List<UtubotProgressConflicts.Conflict> parkedAfterRound(UtubotFilmsProgress store, FakeServer server) throws IOException {
        UtubotFilmProgressSync.sync(store, server, "Den");

        return store.conflicts().pending();
    }

    /** The other TV's 41:00 is on the server; this TV's 12:00 written at {@code updatedAt} is parked against it */
    private static void parkTwelveAgainstFortyOne(UtubotFilmsProgress store, FakeServer server, long updatedAt) throws IOException {
        store.merge(remote(FILM, 12 * MINUTE, 1000, "Den"));
        server.stored.add(new Entry(FILM, "movie", FILM, "Name", "", 0, 0, 41 * MINUTE, 100 * MINUTE, 1500, "Hall", false, 1));
        server.seq = 1;
        store.save(FILM, "movie", FILM, "Name", "", 0, 0, 12 * MINUTE, 100 * MINUTE, updatedAt);
        UtubotFilmProgressSync.sync(store, server, "Den");
        assertEquals("12:00 is parked against 41:00", 1, store.conflicts().pending().size());
    }

    @Test
    public void theResolveRoundTakesTheServersRowThroughTheRealReply() throws Exception {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        FakeServer server = new FakeServer();
        server.stored.add(new Entry(FILM, "movie", FILM, "Name", "", 0, 0, 30 * MINUTE, 100 * MINUTE, 1500, "Hall", false, 1));
        server.seq = 1;
        Entry mine = remote(FILM, 10 * MINUTE, 2000, "Den");
        server.conflicts.add(new UtubotProgressConflicts.Conflict(FILM, mine, server.find(FILM), 2000));
        store.conflicts().add(new UtubotProgressConflicts.Conflict(FILM, mine, server.find(FILM), 2000));

        TinyHttpServer http = resolveRoute(server, null);
        try {
            pointSettingsAt(http);
            UtubotProgressConflictDialog.resolve(mContext, FILM, "furthest", false);

            assertEquals("resolved", store.get(FILM).device);
            assertEquals(30 * MINUTE, store.get(FILM).positionMs);
            assertTrue(store.conflicts().pending().isEmpty());
            assertTrue(server.conflicts.isEmpty());

            UtubotFilmProgressSync.sync(store, server, "Den");

            assertTrue("a round after the resolve parks nothing", store.conflicts().pending().isEmpty());
            assertTrue(server.conflicts.isEmpty());
            assertEquals(30 * MINUTE, store.get(FILM).positionMs);
        } finally {
            http.stop();
        }
    }

    @Test
    public void aDialogResolveWhenTheTvClockIsAheadKeepsTheFurthestAndTheResumePosition() throws Exception {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        FakeServer server = new FakeServer();
        parkTwelveAgainstFortyOne(store, server, FakeServer.SERVER_NOW + 30_000);

        TinyHttpServer http = resolveRoute(server, null);
        try {
            pointSettingsAt(http);
            UtubotProgressConflictDialog.resolve(mContext, FILM, "furthest", false);
        } finally {
            http.stop();
        }

        assertTrue(store.conflicts().pending().isEmpty());
        assertTrue(server.conflicts.isEmpty());
        assertEquals("the viewer's Furthest is the TV's resume position", 41 * MINUTE, store.get(FILM).positionMs);
        assertEquals(41 * MINUTE, store.get(FILM).resumeMs());
        assertEquals(41 * MINUTE, server.find(FILM).positionMs);
    }

    @Test
    public void aLocalChangeWhileTheDialogResolveIsInFlightIsKeptAndTheBaseIsSet() throws Exception {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        FakeServer server = new FakeServer();
        parkTwelveAgainstFortyOne(store, server, FakeServer.SERVER_NOW + 30_000);

        TinyHttpServer http = resolveRoute(server, () -> store.save(FILM, "movie", FILM, "Name", "", 0, 0, 20 * MINUTE, 100 * MINUTE,
                FakeServer.SERVER_NOW + 50_000));
        try {
            pointSettingsAt(http);
            UtubotProgressConflictDialog.resolve(mContext, FILM, "furthest", false);
        } finally {
            http.stop();
        }

        assertEquals("the change made in flight stays", 20 * MINUTE, store.get(FILM).positionMs);
        assertEquals("it is still queued for the server", 1, store.pending().size());
        assertEquals("the base is the server's reply time", FakeServer.SERVER_NOW, store.baseOf(FILM));
        assertTrue(store.conflicts().pending().isEmpty());
    }

    /** The TV's clock runs {@code aheadMs} ahead of the server: its writes are dated after the server's resolve reply */
    private static long tvClock(long aheadMs) {
        return FakeServer.SERVER_NOW + aheadMs;
    }

    @Test
    public void aTvAheadOfTheServerWithFortyOneThenTwelveAndWritesOfFortyOneAndSeventyEndsClosedAtSeventy() throws IOException {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        FakeServer server = new FakeServer();
        store.merge(remote(FILM, 41 * MINUTE, 1000, "Den"));
        server.stored.add(new Entry(FILM, "movie", FILM, "Name", "", 0, 0, 12 * MINUTE, 100 * MINUTE, 1500, "Hall", false, 1));
        server.seq = 1;
        store.save(FILM, "movie", FILM, "Name", "", 0, 0, 41 * MINUTE + 30_000, 100 * MINUTE, tvClock(2_000));
        UtubotFilmProgressSync.sync(store, server, "Den");
        assertEquals(1, store.conflicts().pending().size());

        store.save(FILM, "movie", FILM, "Name", "", 0, 0, 70 * MINUTE, 100 * MINUTE, tvClock(3_000));
        UtubotFilmProgressSync.sync(store, server, "Den");

        assertTrue("closed on the server", server.conflicts.isEmpty());
        assertTrue("closed on this TV", store.conflicts().pending().isEmpty());
        assertEquals("the server ends at 70:00", 70 * MINUTE, server.find(FILM).positionMs);
        assertEquals("this TV resumes at 70:00", 70 * MINUTE, store.get(FILM).resumeMs());
        assertEquals("the base is the server's reply time", FakeServer.SERVER_NOW, store.baseOf(FILM));
        assertTrue("the next round parks nothing", parkedAfterRound(store, server).isEmpty());
    }

    @Test
    public void aTvAheadOfTheServerWithTwelveThenFortyOneAndWritesOfFortyFiveAndSeventyEndsClosedAtSeventy() throws IOException {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        FakeServer server = new FakeServer();
        store.merge(remote(FILM, 12 * MINUTE, 1000, "Den"));
        server.stored.add(new Entry(FILM, "movie", FILM, "Name", "", 0, 0, 41 * MINUTE, 100 * MINUTE, 1500, "Hall", false, 1));
        server.seq = 1;
        store.save(FILM, "movie", FILM, "Name", "", 0, 0, 45 * MINUTE, 100 * MINUTE, tvClock(2_000));
        UtubotFilmProgressSync.sync(store, server, "Den");
        assertEquals(1, store.conflicts().pending().size());

        store.save(FILM, "movie", FILM, "Name", "", 0, 0, 70 * MINUTE, 100 * MINUTE, tvClock(3_000));
        UtubotFilmProgressSync.sync(store, server, "Den");

        assertTrue(server.conflicts.isEmpty());
        assertTrue(store.conflicts().pending().isEmpty());
        assertEquals(70 * MINUTE, server.find(FILM).positionMs);
        assertEquals(70 * MINUTE, store.get(FILM).resumeMs());
        assertTrue(parkedAfterRound(store, server).isEmpty());
    }

    @Test
    public void aTvAheadBy30SecondsResolvedAtOnceWithFurthestResumesAtFortyOne() throws Exception {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        FakeServer server = new FakeServer();
        parkTwelveAgainstFortyOne(store, server, tvClock(30_000));

        TinyHttpServer http = resolveRoute(server, null);
        try {
            pointSettingsAt(http);
            UtubotProgressConflictDialog.resolve(mContext, FILM, UtubotProgressConflicts.CHOICE_FURTHEST, false);
        } finally {
            http.stop();
        }

        assertTrue(store.conflicts().pending().isEmpty());
        assertEquals("this TV resumes at the furthest, 41:00", 41 * MINUTE, store.get(FILM).resumeMs());
        assertEquals(41 * MINUTE, server.find(FILM).positionMs);
    }

    @Test
    public void aNetworkFailureOnTheAutomaticResolveIsRetriedInTheNextRound() throws IOException {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        FakeServer server = new FakeServer();
        store.merge(remote(FILM, 41 * MINUTE, 1000, "Den"));
        server.stored.add(new Entry(FILM, "movie", FILM, "Name", "", 0, 0, 12 * MINUTE, 100 * MINUTE, 1500, "Hall", false, 1));
        server.seq = 1;
        store.save(FILM, "movie", FILM, "Name", "", 0, 0, 41 * MINUTE + 30_000, 100 * MINUTE, BEFORE_SERVER + 2_000);
        UtubotFilmProgressSync.sync(store, server, "Den");

        store.save(FILM, "movie", FILM, "Name", "", 0, 0, 70 * MINUTE, 100 * MINUTE, BEFORE_SERVER + 3_000);
        server.resolveFailure = new IOException("offline");
        UtubotFilmProgressSync.sync(store, server, "Den");

        assertEquals("the failed resolve keeps the conflict", 1, store.conflicts().pending().size());
        assertEquals(1, store.resolveDue().size());

        UtubotFilmProgressSync.sync(store, server, "Den");

        assertTrue(store.conflicts().pending().isEmpty());
        assertTrue(store.resolveDue().isEmpty());
        assertTrue(server.conflicts.isEmpty());
        assertEquals(70 * MINUTE, server.find(FILM).positionMs);
        assertEquals(70 * MINUTE, store.get(FILM).positionMs);
    }

    /** This TV wrote 70:00 against the other TV's 12:00 and the automatic resolve failed on the network: the conflict stays due */
    private static void failTheAutomaticResolveAt70(UtubotFilmsProgress store, FakeServer server) throws IOException {
        store.merge(remote(FILM, 41 * MINUTE, 1000, "Den"));
        server.stored.add(new Entry(FILM, "movie", FILM, "Name", "", 0, 0, 12 * MINUTE, 100 * MINUTE, 1500, "Hall", false, 1));
        server.seq = 1;
        store.save(FILM, "movie", FILM, "Name", "", 0, 0, 41 * MINUTE + 30_000, 100 * MINUTE, BEFORE_SERVER + 2_000);
        UtubotFilmProgressSync.sync(store, server, "Den");

        store.save(FILM, "movie", FILM, "Name", "", 0, 0, 70 * MINUTE, 100 * MINUTE, BEFORE_SERVER + 3_000);
        server.resolveFailure = new IOException("offline");
        UtubotFilmProgressSync.sync(store, server, "Den");

        assertEquals(1, store.resolveDue().size());
    }

    @Test
    public void aWriteMadeAfterAFailedResolveIsSentBeforeTheRetryAndKept() throws IOException {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        FakeServer server = new FakeServer();
        failTheAutomaticResolveAt70(store, server);

        store.save(FILM, "movie", FILM, "Name", "", 0, 0, 90 * MINUTE, 100 * MINUTE, BEFORE_SERVER + 4_000);
        UtubotFilmProgressSync.sync(store, server, "Den");

        assertTrue(store.conflicts().pending().isEmpty());
        assertTrue(store.resolveDue().isEmpty());
        assertTrue(server.conflicts.isEmpty());
        assertEquals("the later write reaches the server", 90 * MINUTE, server.find(FILM).positionMs);
        assertEquals("this TV keeps the later write", 90 * MINUTE, store.get(FILM).positionMs);
        assertTrue(store.pending().isEmpty());
    }

    @Test
    public void aWatchedMarkMadeAfterAFailedResolveIsSentBeforeTheRetryAndKept() throws IOException {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        FakeServer server = new FakeServer();
        failTheAutomaticResolveAt70(store, server);

        store.markWatched(FILM, "movie", "Name", "", BEFORE_SERVER + 4_000);
        UtubotFilmProgressSync.sync(store, server, "Den");

        assertTrue(store.conflicts().pending().isEmpty());
        assertTrue(server.conflicts.isEmpty());
        assertTrue("the watched mark reaches the server", server.find(FILM).isWatched());
        assertTrue("this TV keeps the watched mark", store.get(FILM).isWatched());
        assertTrue(store.pending().isEmpty());
    }

    @Test
    public void aSaveMadeWhileTheBatchIsInFlightIsKeptAfterThePassedResolve() throws IOException {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        FakeServer server = new FakeServer();
        store.merge(remote(FILM, 41 * MINUTE, 1000, "Den"));
        server.stored.add(new Entry(FILM, "movie", FILM, "Name", "", 0, 0, 12 * MINUTE, 100 * MINUTE, 1500, "Hall", false, 1));
        server.seq = 1;
        store.save(FILM, "movie", FILM, "Name", "", 0, 0, 41 * MINUTE + 30_000, 100 * MINUTE, BEFORE_SERVER + 2_000);
        UtubotFilmProgressSync.sync(store, server, "Den");

        store.save(FILM, "movie", FILM, "Name", "", 0, 0, 70 * MINUTE, 100 * MINUTE, BEFORE_SERVER + 3_000);
        server.duringPut = () -> store.save(FILM, "movie", FILM, "Name", "", 0, 0, 90 * MINUTE, 100 * MINUTE, BEFORE_SERVER + 4_000);
        UtubotFilmProgressSync.sync(store, server, "Den");

        assertEquals("the save made in flight stays", 90 * MINUTE, store.get(FILM).positionMs);
        assertEquals("it is still queued", 1, store.pending().size());

        UtubotFilmProgressSync.sync(store, server, "Den");

        assertTrue(store.pending().isEmpty());
        assertTrue(store.conflicts().pending().isEmpty());
        assertEquals(90 * MINUTE, server.find(FILM).positionMs);
        assertEquals(90 * MINUTE, store.get(FILM).positionMs);
    }

    @Test
    public void aSaveMadeWhileTheBatchIsInFlightBelowTheResolvedPositionIsKeptAndSent() throws IOException {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        FakeServer server = new FakeServer();
        store.merge(remote(FILM, 41 * MINUTE, 1000, "Den"));
        server.stored.add(new Entry(FILM, "movie", FILM, "Name", "", 0, 0, 12 * MINUTE, 100 * MINUTE, 1500, "Hall", false, 1));
        server.seq = 1;
        store.save(FILM, "movie", FILM, "Name", "", 0, 0, 41 * MINUTE + 30_000, 100 * MINUTE, BEFORE_SERVER + 2_000);
        UtubotFilmProgressSync.sync(store, server, "Den");

        store.save(FILM, "movie", FILM, "Name", "", 0, 0, 70 * MINUTE, 100 * MINUTE, BEFORE_SERVER + 3_000);
        server.duringPut = () -> store.save(FILM, "movie", FILM, "Name", "", 0, 0, 50 * MINUTE, 100 * MINUTE, BEFORE_SERVER + 4_000);
        UtubotFilmProgressSync.sync(store, server, "Den");

        assertEquals("the save made in flight stays", 50 * MINUTE, store.get(FILM).positionMs);
        assertEquals("it is still queued", 1, store.pending().size());

        UtubotFilmProgressSync.sync(store, server, "Den");

        assertTrue(store.pending().isEmpty());
        assertTrue(server.conflicts.isEmpty());
        assertEquals(50 * MINUTE, server.find(FILM).positionMs);
        assertEquals(50 * MINUTE, store.get(FILM).positionMs);
    }

    /** The other TV's 41:00 is on the server with an open conflict against 12:00; this TV holds an unsent 45:00 */
    private static void unsentFortyFiveAgainstFortyOne(UtubotFilmsProgress store, FakeServer server) {
        Entry other = remote(FILM, 12 * MINUTE, 1000, "Den");
        store.merge(other);
        server.stored.add(new Entry(FILM, "movie", FILM, "Name", "", 0, 0, 41 * MINUTE, 100 * MINUTE, 1500, "Hall", false, 1));
        server.seq = 1;
        server.conflicts.add(new Conflict(FILM, other, server.find(FILM), FakeServer.SERVER_NOW));
        store.conflicts().add(new Conflict(FILM, other, server.find(FILM), FakeServer.SERVER_NOW));
        store.save(FILM, "movie", FILM, "Name", "", 0, 0, 45 * MINUTE, 100 * MINUTE, BEFORE_SERVER + 2_000);
    }

    private void answerDialogWithUnsentRow(UtubotFilmsProgress store, FakeServer server, String choice) throws Exception {
        TinyHttpServer http = resolveRoute(server, null);
        try {
            pointSettingsAt(http);
            UtubotProgressConflictDialog.resolve(mContext, FILM, choice, false);
        } finally {
            http.stop();
        }
    }

    @Test
    public void anUnsentRowIsKeptWhenTheDialogAnswerIsFurthestAndItIsTheFurther() throws Exception {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        FakeServer server = new FakeServer();
        unsentFortyFiveAgainstFortyOne(store, server);

        answerDialogWithUnsentRow(store, server, UtubotProgressConflicts.CHOICE_FURTHEST);

        assertTrue(store.conflicts().pending().isEmpty());
        assertEquals("45:00 beats the other side's 41:00", 45 * MINUTE, store.get(FILM).positionMs);
        assertEquals("it stays queued", 1, store.pending().size());
        assertEquals("the base is the server's reply time", FakeServer.SERVER_NOW, store.baseOf(FILM));

        UtubotFilmProgressSync.sync(store, server, "Den");

        assertTrue(store.pending().isEmpty());
        assertEquals(45 * MINUTE, server.find(FILM).positionMs);
    }

    @Test
    public void anUnsentWatchedMarkIsKeptWhenTheDialogAnswerIsFurthest() throws Exception {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        FakeServer server = new FakeServer();
        unsentFortyFiveAgainstFortyOne(store, server);
        store.markWatched(FILM, "movie", "Name", "", BEFORE_SERVER + 3_000);

        answerDialogWithUnsentRow(store, server, UtubotProgressConflicts.CHOICE_FURTHEST);

        assertTrue(store.conflicts().pending().isEmpty());
        assertTrue("the watched mark beats the other side's 41:00", store.get(FILM).isWatched());
        assertEquals(1, store.pending().size());

        UtubotFilmProgressSync.sync(store, server, "Den");

        assertTrue(store.pending().isEmpty());
        assertTrue("the server keeps the watched mark", server.find(FILM).isWatched());
        assertTrue(store.get(FILM).isWatched());
    }

    @Test
    public void aSaveMadeDuringTheAutomaticResolveRequestIsKeptAndSentNext() throws IOException {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        FakeServer server = new FakeServer();
        store.merge(remote(FILM, 41 * MINUTE, 1000, "Den"));
        server.stored.add(new Entry(FILM, "movie", FILM, "Name", "", 0, 0, 12 * MINUTE, 100 * MINUTE, 1500, "Hall", false, 1));
        server.seq = 1;
        store.save(FILM, "movie", FILM, "Name", "", 0, 0, 41 * MINUTE + 30_000, 100 * MINUTE, BEFORE_SERVER + 2_000);
        UtubotFilmProgressSync.sync(store, server, "Den");

        store.save(FILM, "movie", FILM, "Name", "", 0, 0, 70 * MINUTE, 100 * MINUTE, BEFORE_SERVER + 3_000);
        server.duringResolve = () -> store.save(FILM, "movie", FILM, "Name", "", 0, 0, 90 * MINUTE, 100 * MINUTE, BEFORE_SERVER + 4_000);
        UtubotFilmProgressSync.sync(store, server, "Den");

        assertTrue(server.conflicts.isEmpty());
        assertEquals("the save made during the resolve stays", 90 * MINUTE, store.get(FILM).positionMs);
        assertEquals("it is still queued", 1, store.pending().size());

        UtubotFilmProgressSync.sync(store, server, "Den");

        assertTrue(store.pending().isEmpty());
        assertEquals(90 * MINUTE, server.find(FILM).positionMs);
        assertEquals(90 * MINUTE, store.get(FILM).positionMs);
    }

    @Test
    public void aRetryRunsAfterTheWritesOfTheRoundThatRetries() throws IOException {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        FakeServer server = new FakeServer();
        failTheAutomaticResolveAt70(store, server);
        server.calls.clear();

        store.save(FILM, "movie", FILM, "Name", "", 0, 0, 90 * MINUTE, 100 * MINUTE, BEFORE_SERVER + 4_000);
        UtubotFilmProgressSync.sync(store, server, "Den");

        assertEquals("the write is sent before the retry", Arrays.asList("put " + FILM, "resolve " + FILM), server.calls);
        assertTrue(store.resolveDue().isEmpty());
    }

    @Test
    public void aRetryOfAResolveWithNoWriteIsStillSentAfterTheRound() throws IOException {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        FakeServer server = new FakeServer();
        failTheAutomaticResolveAt70(store, server);
        server.calls.clear();

        UtubotFilmProgressSync.sync(store, server, "Den");

        assertEquals(Collections.singletonList("resolve " + FILM), server.calls);
        assertTrue(store.conflicts().pending().isEmpty());
        assertEquals(70 * MINUTE, server.find(FILM).positionMs);
    }

    @Test
    public void anUnsentRowIsNotReplacedByAnOlderReplyForTheOtherSide() throws Exception {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        FakeServer server = new FakeServer();
        unsentFortyFiveAgainstFortyOne(store, server);

        answerDialogWithUnsentRow(store, server, UtubotProgressConflicts.CHOICE_THEIRS);

        assertTrue(store.conflicts().pending().isEmpty());
        assertEquals("the older reply does not replace the unsent row", 45 * MINUTE, store.get(FILM).positionMs);
        assertEquals(1, store.pending().size());
        assertEquals("the base is the server's reply time", FakeServer.SERVER_NOW, store.baseOf(FILM));
    }

    @Test
    public void anUnsentRowIsNotReplacedByAnOlderReplyForThisTv() throws Exception {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        FakeServer server = new FakeServer();
        unsentFortyFiveAgainstFortyOne(store, server);

        answerDialogWithUnsentRow(store, server, UtubotProgressConflicts.CHOICE_MINE);

        assertTrue(store.conflicts().pending().isEmpty());
        assertEquals("the older reply does not replace the unsent row", 45 * MINUTE, store.get(FILM).positionMs);
        assertEquals(1, store.pending().size());
    }

    @Test
    public void aParkedConflictIsPendingAfterASyncRoundAndShownOnlyWhenTheTriggersAllow() throws IOException {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        FakeServer server = new FakeServer();
        store.merge(remote(FILM, 10 * MINUTE, 1000, "Den"));
        server.stored.add(new Entry(FILM, "movie", FILM, "Name", "", 0, 0, 40 * MINUTE, 100 * MINUTE, 1500, "Hall", false, 1));
        server.seq = 1;
        store.save(FILM, "movie", FILM, "Name", "", 0, 0, 12 * MINUTE, 100 * MINUTE, 2000);

        assertTrue("the round reports the parked conflict as a change", UtubotFilmProgressSync.sync(store, server, "Den"));
        List<UtubotProgressConflicts.Conflict> pending = store.conflicts().pending();
        assertEquals(1, pending.size());

        assertSame(pending.get(0), UtubotProgressConflictDialog.nextToShow(true, false, "ask", pending, new HashSet<String>(), false, false));
        assertNull("never during playback", UtubotProgressConflictDialog.nextToShow(true, true, "ask", pending, new HashSet<String>(), false, false));
        assertNull("never in the background", UtubotProgressConflictDialog.nextToShow(false, false, "ask", pending, new HashSet<String>(), false, false));
        assertNull("not while the rule is furthest", UtubotProgressConflictDialog.nextToShow(true, false, "furthest", pending, new HashSet<String>(), false, false));
        assertNull("not over a dialog already up", UtubotProgressConflictDialog.nextToShow(true, false, "ask", pending, new HashSet<String>(), false, true));
    }

    @Test
    public void theFilmsBrowseOpenWakesASnoozedConflict() throws IOException {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        FakeServer server = new FakeServer();
        parkTheFirstWrite(store, server);
        List<UtubotProgressConflicts.Conflict> pending = store.conflicts().pending();

        UtubotProgressConflictDialog.wake();
        UtubotProgressConflictDialog.snooze(FILM);
        assertNull("Back keeps it hidden", UtubotProgressConflictDialog.nextToShow(true, false, "ask", pending,
                UtubotProgressConflictDialog.snoozed(), false, false));

        UtubotProgressConflictDialog.filmsBrowseOpened();
        assertSame("the films browse opening shows it again", pending.get(0), UtubotProgressConflictDialog.nextToShow(true, false, "ask",
                pending, UtubotProgressConflictDialog.snoozed(), false, false));
    }

    @Test
    public void theBackOfTheDialogSnoozesItsConflictAndTheSyncRoundDoesNotWakeIt() throws IOException {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        FakeServer server = new FakeServer();
        parkTheFirstWrite(store, server);
        Conflict conflict = store.conflicts().pending().get(0);
        UtubotProgressConflictDialog.wake();

        UtubotProgressConflictDialog.backOf(conflict).run();
        UtubotFilmProgressSync.sync(store, server, "Den");

        assertNull("Back keeps the conflict hidden through a sync round", UtubotProgressConflictDialog.nextToShow(true, false, "ask",
                store.conflicts().pending(), UtubotProgressConflictDialog.snoozed(), false, false));
        UtubotProgressConflictDialog.wake();
    }

    @Test
    public void aSyncRoundThatParksAConflictShowsItOnlyWhileTheTriggersAllow() throws IOException {
        UtubotFilmsProgress store = new UtubotFilmsProgress(mContext);
        FakeServer server = new FakeServer();
        parkTheFirstWrite(store, server);
        List<Conflict> pending = store.conflicts().pending();
        UtubotProgressConflictDialog.wake();

        assertSame("the after-sync caller shows the parked conflict", pending.get(0), UtubotProgressConflictDialog.nextToShow(true, false,
                "ask", pending, UtubotProgressConflictDialog.snoozed(), false, false));
        assertNull("the after-sync caller does not show it during playback", UtubotProgressConflictDialog.nextToShow(true, true, "ask",
                pending, UtubotProgressConflictDialog.snoozed(), false, false));
    }
}
