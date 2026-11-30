package com.liskovsoft.smartyoutubetv2.common.utubot;

import org.junit.Test;

import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executor;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicReference;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertSame;
import static org.junit.Assert.assertTrue;

/** The TV announces a film once per process, and only with the switch on */
public class UtubotAutoCutsTest {
    @Test
    public void aFilmIsAnnouncedOnce() {
        assertTrue(UtubotAutoCuts.shouldAsk(true, false, "tt-once"));
        assertFalse(UtubotAutoCuts.shouldAsk(true, false, "tt-once"));
    }

    @Test
    public void aFailedCallIsTriedAgainTheNextTimeTheDetailsOpen() {
        assertTrue(UtubotAutoCuts.shouldAsk(true, false, "tt-retry"));
        UtubotAutoCuts.forget("tt-retry");
        assertTrue(UtubotAutoCuts.shouldAsk(true, false, "tt-retry"));
    }

    @Test
    public void theSwitchOffAnnouncesNothingAndKeepsTheTitleFreeForLater() {
        assertFalse(UtubotAutoCuts.shouldAsk(false, false, "tt-off"));
        assertTrue(UtubotAutoCuts.shouldAsk(true, false, "tt-off"));
    }

    @Test
    public void aSeriesIsNeverAnnounced() {
        assertFalse(UtubotAutoCuts.shouldAsk(true, true, "tt-series"));
    }

    @Test
    public void aMissingTitleIsNotAnnounced() {
        assertFalse(UtubotAutoCuts.shouldAsk(true, false, null));
    }

    private static final long HANG_MS = 60_000;
    private static final long RETURN_BUDGET_MS = 500;
    private static final long WAIT_S = 5;

    private static class Done implements UtubotAutoCuts.Result {
        final CountDownLatch finished = new CountDownLatch(1);
        final AtomicReference<Throwable> error = new AtomicReference<>();
        volatile int queued = -1;

        @Override
        public void onDone(int queued) {
            this.queued = queued;
            finished.countDown();
        }

        @Override
        public void onFailed(Throwable error) {
            this.error.set(error);
            finished.countDown();
        }
    }

    @Test
    public void aRequestThatHangsNeverHoldsTheCaller() throws Exception {
        CountDownLatch release = new CountDownLatch(1);
        long start = System.nanoTime();

        UtubotAutoCuts.askInBackground("tt-hang", () -> {
            release.await(HANG_MS, TimeUnit.MILLISECONDS);
            return 1;
        }, new Done());

        assertTrue(TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - start) < RETURN_BUDGET_MS);
        release.countDown();
    }

    @Test
    public void aFailingRequestFreesTheTitleAndReportsTheError() throws Exception {
        assertTrue(UtubotAutoCuts.shouldAsk(true, false, "tt-fail"));
        Done done = new Done();
        IllegalStateException boom = new IllegalStateException("server down");

        UtubotAutoCuts.askInBackground("tt-fail", () -> {
            throw boom;
        }, done);

        assertTrue(done.finished.await(WAIT_S, TimeUnit.SECONDS));
        assertSame(boom, done.error.get());
        assertTrue(UtubotAutoCuts.shouldAsk(true, false, "tt-fail"));
    }

    @Test
    public void anErrorOfTheRequestDoesNotEscapeTheBackgroundThread() throws Exception {
        Done done = new Done();

        UtubotAutoCuts.askInBackground("tt-error", () -> {
            throw new NoSuchMethodError("probe");
        }, done);

        assertTrue(done.finished.await(WAIT_S, TimeUnit.SECONDS));
        assertTrue(done.error.get() instanceof NoSuchMethodError);
    }

    @Test
    public void theQueuedCountComesBack() throws Exception {
        Done done = new Done();

        UtubotAutoCuts.askInBackground("tt-ok", () -> 2, done);

        assertTrue(done.finished.await(WAIT_S, TimeUnit.SECONDS));
        assertEquals(2, done.queued);
    }

    @Test
    public void aRefusedExecutorLeavesTheCallerUntouched() {
        Executor refusing = task -> {
            throw new java.util.concurrent.RejectedExecutionException("shut down");
        };
        assertTrue(UtubotAutoCuts.shouldAsk(true, false, "tt-refused"));

        UtubotAutoCuts.askInBackground(refusing, "tt-refused", () -> 1, new Done());

        assertTrue(UtubotAutoCuts.shouldAsk(true, false, "tt-refused"));
    }
}
