package com.liskovsoft.smartyoutubetv2.common.utubot;

import androidx.annotation.NonNull;

import io.reactivex.Observable;
import io.reactivex.exceptions.UndeliverableException;
import io.reactivex.functions.Consumer;
import io.reactivex.plugins.RxJavaPlugins;

import java.io.IOException;
import java.io.InterruptedIOException;
import java.net.SocketException;
import java.util.concurrent.Callable;

/**
 * Rx helpers that end quietly when the flow is disposed in the middle of a blocking request.
 * <p>
 * Disposing a flow interrupts the io thread and cancels the call; the request then throws an {@link InterruptedIOException} (or a
 * {@link SocketException}) with nobody left to hear it. RxJava hands such an error to the global handler as an
 * {@link UndeliverableException}, which kills the process when no handler is set. {@link #fromCallable} drops it, and
 * {@link #install} sets a handler that drops the same class of errors and gives every other error to the one SmartTube set.
 */
public final class UtubotRx {
    private UtubotRx() {
    }

    /**
     * Like {@code Observable.fromCallable}, but nothing is emitted or thrown after the dispose. The call is not started on its own
     * thread: add {@code subscribeOn}.
     */
    public static <T> Observable<T> fromCallable(@NonNull Callable<? extends T> callable) {
        return Observable.create(emitter -> {
            T value;

            try {
                value = callable.call();
            } catch (Throwable error) {
                if (!emitter.isDisposed()) {
                    emitter.onError(error);
                }

                return;
            }

            if (emitter.isDisposed()) {
                return;
            }

            if (value == null) {
                emitter.onError(new NullPointerException("The callable returned null"));
                return;
            }

            emitter.onNext(value);
            emitter.onComplete();
        });
    }

    /**
     * The errors that are the normal result of disposing a request in flight, or of a connection that went away with nobody
     * listening: {@link UndeliverableException}s (also nested) whose cause is an {@link IOException} (that covers the interrupted and
     * the socket ones), an {@link InterruptedException} or a {@link SocketException}, and the same causes thrown bare. Bugs
     * (NullPointerException, IllegalArgumentException, IllegalStateException and the like) are never benign.
     */
    public static boolean isBenign(Throwable error) {
        Throwable cause = error;

        for (int depth = 0; cause instanceof UndeliverableException && cause.getCause() != null && depth < MAX_CAUSE_DEPTH; depth++) {
            cause = cause.getCause();
        }

        return cause instanceof IOException || cause instanceof InterruptedException;
    }

    /**
     * From the application, and again from the splash screen where SmartTube sets its own (a no-op by then): SmartTube's handler is set first and gets every error that is not benign.
     */
    public static synchronized void install(@NonNull Runnable setSmartTubeHandler) {
        if (sInstalled) {
            return;
        }

        sInstalled = true;
        setSmartTubeHandler.run();
        Consumer<? super Throwable> previous = RxJavaPlugins.getErrorHandler();

        RxJavaPlugins.setErrorHandler(error -> {
            if (isBenign(error)) {
                UtubotPlayerLog.error("rx.undeliverable.ignored", error);
                return;
            }

            if (previous != null) {
                previous.accept(error);
                return;
            }

            Thread thread = Thread.currentThread();
            thread.getUncaughtExceptionHandler().uncaughtException(thread, error);
        });
    }

    @androidx.annotation.VisibleForTesting
    static synchronized void resetForTesting() {
        sInstalled = false;
    }

    private static final int MAX_CAUSE_DEPTH = 8;
    private static boolean sInstalled;
}
