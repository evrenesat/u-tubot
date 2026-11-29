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
}
