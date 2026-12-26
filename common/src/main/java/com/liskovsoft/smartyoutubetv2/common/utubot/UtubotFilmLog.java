package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;
import android.util.Log;

import com.liskovsoft.sharedutils.helpers.MessageHelpers;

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

    /** The text that names the proxy when the failure is the proxy's own, the refusal of the account when it is that, else the generic one */
    public static int messageFor(Throwable error, int generic) {
        UtubotRdRefusal.Reason refusal = UtubotRdRefusal.reasonOf(error);

        if (refusal != null) {
            int message = UtubotRdRefusal.messageRes(refusal);

            if (message != 0) {
                return message;
            }
        }

        return UtubotRdProxy.isUnreachable(error) ? blockedMessage() : generic;
    }

    /** Says plainly what a refusal of the account means, for a screen that has no message of its own */
    public static void showRefusal(Context context, UtubotRdRefusal.Reason reason) {
        int message = UtubotRdRefusal.messageRes(reason);

        MessageHelpers.showLongMessage(context, context.getString(message == 0
                ? com.liskovsoft.smartyoutubetv2.common.R.string.utubot_films_stream_error : message));
    }

    /**
     * The text a Real-Debrid request that never left ends with: while this TV waits for its server's first answer about the proxy it
     * waits for that answer, and only once the server has spoken is it the proxy's own failure.
     */
    public static int blockedMessage() {
        return UtubotSettings.isAwaitingServer()
                ? com.liskovsoft.smartyoutubetv2.common.R.string.utubot_rd_proxy_waiting
                : com.liskovsoft.smartyoutubetv2.common.R.string.utubot_rd_proxy_unreachable;
    }

    /** Whether a proxy is set and does not answer now (a TCP connect: never on the main thread) */
    public static boolean proxyDown() {
        UtubotRdProxy.Config proxy = UtubotRdProxy.current();

        return proxy.isSet() && !proxy.reachable();
    }

    public static void skipped(String step, String reason) {
        Log.i(TAG, step + " skipped: " + reason);
    }

    /** Only the app's own messages, which never quote an address; the message of a foreign exception can */
    static String describe(Throwable error) {
        String message = error.getMessage();

        return error instanceof java.io.IOException && message != null && (message.startsWith("The backend") || message.startsWith("The catalogue")
                || message.startsWith("Real-Debrid refused") || message.equals(UtubotRdProxy.UNREACHABLE))
                ? message : "";
    }
}
