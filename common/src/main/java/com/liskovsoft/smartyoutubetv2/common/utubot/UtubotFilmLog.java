package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.util.Log;

/**
 * One line in logcat (tag {@code UtubotFilms}) for each step of the film data path that fails or is skipped. A line names the step, the
 * request path without its query and the kind of error; it never holds an address, a token or a title.
 */
public final class UtubotFilmLog {
    public static final String TAG = "UtubotFilms";

    private UtubotFilmLog() {
    }

    public static void failed(String step, String path, Throwable error) {
        Log.w(TAG, step + " failed" + (path == null ? "" : " " + path) + ": " + error.getClass().getSimpleName() + " " + describe(error));

        if (UtubotRdProxy.isUnreachable(error)) {
            UtubotPlayerLog.event("rd.proxy.unreachable", step); // the diagnostics report shows it
        }
    }

    public static void skipped(String step, String reason) {
        Log.i(TAG, step + " skipped: " + reason);
    }

    /** Only the app's own messages, which never quote an address; the message of a foreign exception can */
    static String describe(Throwable error) {
        String message = error.getMessage();

        return error instanceof java.io.IOException && message != null && (message.startsWith("The backend") || message.startsWith("The catalogue")
                || message.equals(UtubotRdProxy.UNREACHABLE))
                ? message : "";
    }
}
