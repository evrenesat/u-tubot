package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotStremioClient.ImportedItem;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotStremioClient.ImportResult;

import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import java.io.IOException;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.concurrent.atomic.AtomicInteger;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

/** The no-button copy of the server's library: when it asks, what it keeps, and what a failure leaves. */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotFilmsLibrarySyncTest {
    private static final long MINUTE = 60_000;
    private UtubotFilmsWatchlist mWatchlist;
    private final AtomicInteger mCalls = new AtomicInteger();

    @Before
    public void setUp() {
        Context context = RuntimeEnvironment.application;
        context.getSharedPreferences("utubot_films_watchlist", Context.MODE_PRIVATE).edit().clear().commit();
        mWatchlist = new UtubotFilmsWatchlist(context);
    }

    private ImportResult library(boolean connected) {
        return new ImportResult(1, 1, 0, 0, new ArrayList<>(), Arrays.asList(
                new ImportedItem("tt1", "movie", "tt1", "One", "", 0, 0, 20 * MINUTE, false, 0, 90 * MINUTE, 5)),
                connected);
    }

    private UtubotFilmsLibrarySync sync(UtubotFilmsLibrarySync.Source source) {
        return new UtubotFilmsLibrarySync(mWatchlist, () -> {
            mCalls.incrementAndGet();
            return source.library();
        });
    }

    @Test
    public void aTvThatNeverSyncedFillsContinueWatchingWithoutAButton() {
        assertTrue(sync(() -> library(true)).syncIfOlderThan(UtubotFilmsLibrarySync.OPEN_MIN_AGE_MS, System.currentTimeMillis()));

        assertEquals(1, mWatchlist.resume().size());
        assertEquals("One", mWatchlist.resume().get(0).name);
    }

    @Test
    public void aFreshCopyIsNotAskedForAgain() {
        UtubotFilmsLibrarySync sync = sync(() -> library(true));
        long now = System.currentTimeMillis();

        assertTrue(sync.syncIfOlderThan(UtubotFilmsLibrarySync.CYCLE_MIN_AGE_MS, now));
        assertFalse(sync.syncIfOlderThan(UtubotFilmsLibrarySync.CYCLE_MIN_AGE_MS, now + 5 * MINUTE));
        assertEquals(1, mCalls.get());

        assertTrue(sync.syncIfOlderThan(UtubotFilmsLibrarySync.CYCLE_MIN_AGE_MS, now + 16 * MINUTE));
        assertEquals(2, mCalls.get());
    }

    @Test
    public void anAccountThatIsNotConnectedChangesNothing() {
        assertFalse(sync(() -> library(false)).syncIfOlderThan(0, System.currentTimeMillis()));

        assertTrue(mWatchlist.resume().isEmpty());
        assertEquals(0, mWatchlist.syncedAtMs());
    }

    @Test
    public void aServerThatCannotBeReachedKeepsTheLastCopy() {
        long now = System.currentTimeMillis();

        sync(() -> library(true)).syncIfOlderThan(0, now);

        assertFalse(sync(() -> {
            throw new IOException("The backend could not be reached");
        }).syncIfOlderThan(0, now + 20 * MINUTE));

        assertEquals(1, mWatchlist.resume().size());
    }

    @Test
    public void aRefusedTokenGivesOnePlainLineAndKeepsTheLastCopy() {
        long now = System.currentTimeMillis();
        sync(() -> library(true)).syncIfOlderThan(0, now);

        UtubotFilmsLibrarySync.Outcome outcome = sync(() -> {
            throw new IOException("The backend returned HTTP 401");
        }).syncOutcome(0, now + 20 * MINUTE);

        assertTrue(outcome.isFailed());
        assertFalse(outcome.changed);
        assertFalse(outcome.notice.contains("401"));
        assertFalse(outcome.notice.contains("\n"));
        assertEquals(1, mWatchlist.resume().size());
    }

    @Test
    public void anUnreachableServerAndAnOddAnswerHaveTheirOwnPlainLine() {
        UtubotFilmsLibrarySync.Outcome unreachable = sync(() -> {
            throw new IOException("The backend could not be reached (UnknownHostException)");
        }).syncOutcome(0, System.currentTimeMillis());
        UtubotFilmsLibrarySync.Outcome odd = sync(() -> {
            throw new IOException("The backend answer is not readable");
        }).syncOutcome(0, System.currentTimeMillis());

        assertTrue(unreachable.notice.contains("cannot be reached"));
        assertTrue(odd.isFailed());
        assertFalse(odd.notice.contains("readable"));
    }

    @Test
    public void aRoundThatWasNotDueIsNotAFailure() {
        long now = System.currentTimeMillis();
        sync(() -> library(true)).syncIfOlderThan(0, now);

        assertFalse(sync(() -> {
            throw new IOException("x");
        }).syncOutcome(UtubotFilmsLibrarySync.CYCLE_MIN_AGE_MS, now + MINUTE).isFailed());
    }

    private static final String CONTINUE_BODY = "{\"seq\":3,\"more\":false,\"items\":[{\"title_id\":\"tt0112442\",\"type\":\"movie\","
            + "\"name\":\"One\",\"poster\":\"\",\"kind\":\"resume\",\"id\":\"tt0112442\",\"season\":0,\"episode\":0,\"episode_title\":\"\","
            + "\"position_ms\":1200000,\"duration_ms\":6000000,\"updated_ms\":1699999000000,\"device\":\"Living room\",\"reason\":null}],"
            + "\"hidden\":[]}";

    /** The stores the films round reads, cleared so the round starts from what a new TV has */
    private void clearRoundStores() {
        for (String name : Arrays.asList("utubot_films_continue", "utubot_films_progress", "utubot_films_progress_sync",
                "utubot_films_progress_conflicts", "utubot_films_dismissed", "utubot_film_states")) {
            RuntimeEnvironment.application.getSharedPreferences(name, Context.MODE_PRIVATE).edit().clear().commit();
        }
    }

    @Test
    public void aChangedContinueListMakesTheRoundOutcomeChanged() throws IOException {
        clearRoundStores();
        TinyHttpServer http = new TinyHttpServer();
        http.on("/v1/films/library", request -> new TinyHttpServer.Response(200, "{\"connected\":false}"));
        http.on("/v1/films/states", request -> new TinyHttpServer.Response(200, "{\"seq\":0,\"more\":false,\"items\":[]}"));
        http.on("/v1/films/prefs/progress", request -> new TinyHttpServer.Response(200, "{\"progress_conflict\":\"furthest\"}"));
        http.on("/v1/films/progress", request -> request.path.endsWith("/conflicts")
                ? new TinyHttpServer.Response(200, "{\"items\":[]}")
                : new TinyHttpServer.Response(200, "{\"seq\":0,\"more\":false,\"items\":[]}"));
        http.on("/v1/films/continue", request -> {
            TinyHttpServer.Response response = new TinyHttpServer.Response(200, CONTINUE_BODY);
            response.headers.put("etag", "\"list-1\"");

            return response;
        });

        UtubotSettings settings = UtubotSettings.instance(RuntimeEnvironment.application);
        settings.setUrl("http://127.0.0.1:" + http.getPort() + "/");
        settings.setToken("token");

        try {
            UtubotFilmsLibrarySync.Outcome outcome = UtubotFilmsLibrarySync.outcomeInApp(RuntimeEnvironment.application, 0);

            assertTrue("the continue list changed the round", outcome.changed);
            assertFalse(outcome.isFailed());
            assertEquals("the list is kept as this TV's copy", 1,
                    new UtubotFilmsContinue(RuntimeEnvironment.application).stored().items.size());
        } finally {
            settings.setUrl("");
            http.stop();
        }
    }
}
