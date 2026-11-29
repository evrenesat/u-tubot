package com.liskovsoft.smartyoutubetv2.common.utubot;

import io.reactivex.exceptions.UndeliverableException;
import io.reactivex.observers.TestObserver;
import io.reactivex.plugins.RxJavaPlugins;

import org.junit.After;
import org.junit.Test;

import java.io.IOException;
import java.io.InterruptedIOException;
import java.net.SocketException;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicReference;

import io.reactivex.schedulers.Schedulers;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertSame;
import static org.junit.Assert.assertTrue;

public class UtubotRxTest {
    @After
    public void tearDown() {
        RxJavaPlugins.reset();
    }

    @Test
    public void disposalNoiseIsBenign() {
        assertTrue(UtubotRx.isBenign(new UndeliverableException(new InterruptedIOException("interrupted"))));
        assertTrue(UtubotRx.isBenign(new UndeliverableException(new IOException("Canceled"))));
        assertTrue(UtubotRx.isBenign(new UndeliverableException(new SocketException("Socket closed"))));
        assertTrue(UtubotRx.isBenign(new UndeliverableException(new InterruptedException())));
        assertTrue(UtubotRx.isBenign(new UndeliverableException(new UndeliverableException(new InterruptedIOException()))));
        assertTrue(UtubotRx.isBenign(new InterruptedIOException()));
        assertTrue(UtubotRx.isBenign(new InterruptedException()));
    }

    @Test
    public void bugsAreNeverBenign() {
        assertFalse(UtubotRx.isBenign(new UndeliverableException(new NullPointerException())));
        assertFalse(UtubotRx.isBenign(new UndeliverableException(new IllegalArgumentException("x"))));
        assertFalse(UtubotRx.isBenign(new UndeliverableException(new IllegalStateException("x"))));
        assertFalse(UtubotRx.isBenign(new NullPointerException()));
        assertFalse(UtubotRx.isBenign(new IllegalStateException("x", new IOException())));
        assertFalse(UtubotRx.isBenign(new UndeliverableException(null)));
    }

    @Test
    public void installedHandlerDropsBenignAndForwardsTheRest() throws Exception {
        UtubotRx.resetForTesting();
        AtomicReference<Throwable> forwarded = new AtomicReference<>();
        UtubotRx.install(() -> RxJavaPlugins.setErrorHandler(forwarded::set));

        RxJavaPlugins.onError(new InterruptedIOException("interrupted"));
        assertNull(forwarded.get());

        IllegalStateException bug = new IllegalStateException("bug");
        RxJavaPlugins.onError(bug);
        assertSame(bug, forwarded.get());
    }

    @Test
    public void fromCallableDisposedInFlightEndsQuietly() throws Exception {
        AtomicReference<Throwable> undeliverable = new AtomicReference<>();
        RxJavaPlugins.setErrorHandler(undeliverable::set);
        CountDownLatch started = new CountDownLatch(1);
        CountDownLatch proceed = new CountDownLatch(1);

        TestObserver<String> observer = UtubotRx.<String>fromCallable(() -> {
            started.countDown();
            proceed.await();
            throw new InterruptedIOException("interrupted");
        }).subscribeOn(Schedulers.io()).test();

        assertTrue(started.await(5, TimeUnit.SECONDS));
        observer.dispose();
        proceed.countDown();
        Thread.sleep(200);

        assertNull(undeliverable.get());
        observer.assertNoErrors();
        observer.assertNoValues();
    }

    @Test
    public void fromCallableEmitsAndFailsWhileSubscribed() {
        UtubotRx.fromCallable(() -> "a").test().assertValue("a").assertComplete();
        UtubotRx.fromCallable(() -> {
            throw new IOException("down");
        }).test().assertError(IOException.class);
        assertEquals(1, UtubotRx.fromCallable(() -> 1).test().values().size());
    }
}
