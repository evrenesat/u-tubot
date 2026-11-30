package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;

import androidx.annotation.Nullable;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.VideoMeta;

import java.util.HashSet;
import java.util.Set;
import java.util.concurrent.Executor;
import java.util.concurrent.Executors;

/**
 * Cuts the server builds by itself (UTB-521). The TV only says what it opened: a film's details ask for a Trailer of the release the
 * Play button would use. The server decides (the account's switch, a film and not an episode, one per release) and builds the cut in the
 * background behind the viewer's own cuts. The channel rules are set in the web settings; the TV reads them for its settings screen.
 */
public final class UtubotAutoCuts {
    private static final Set<String> sAsked = new HashSet<>();
    private static final Executor BACKGROUND = Executors.newCachedThreadPool(task -> {
        Thread thread = new Thread(task, "utubot-auto-cuts");
        thread.setDaemon(true);

        return thread;
    });

    /** What the background thread does: the whole request, from resolving the release to the server's answer */
    public interface Request {
        /** @return how many cuts the server queued */
        int run() throws Exception;
    }

    /** Hears how the background request ended; called on the background thread */
    public interface Result {
        void onDone(int queued);

        void onFailed(Throwable error);
    }

    private UtubotAutoCuts() {
    }

    /**
     * Whether the details of this title should announce it now: the Trailer switch is on, it is a film and not a series, and this process
     * has not announced the title yet. The server still decides; this only keeps the TV from repeating the work each time they open.
     */
    public static synchronized boolean shouldAsk(boolean trailerOn, boolean isSeries, @Nullable String titleId) {
        return trailerOn && !isSeries && titleId != null && sAsked.add(titleId);
    }

    /**
     * Runs the whole request on its own daemon thread and returns at once: it never touches the caller's thread or its pool, so a slow
     * or dead server, a probe that hangs or any error (also an Error) cannot delay or break the screen that asked. A failure makes the
     * title askable again.
     */
    public static void askInBackground(@Nullable String titleId, Request request, Result result) {
        askInBackground(BACKGROUND, titleId, request, result);
    }

    static void askInBackground(Executor executor, @Nullable String titleId, Request request, Result result) {
        try {
            executor.execute(() -> {
                try {
                    result.onDone(request.run());
                } catch (Throwable e) {
                    forget(titleId);
                    result.onFailed(e);
                }
            });
        } catch (RuntimeException e) {
            forget(titleId);
        }
    }

    /** A failed call is tried again the next time the details open */
    public static synchronized void forget(@Nullable String titleId) {
        sAsked.remove(titleId);
    }

    /**
     * Asks for the Trailer of a film release; blocking (the caller runs it off the main thread).
     *
     * @return how many cuts the server queued, 0 when it asked for none or the TV is not connected
     */
    public static int askTrailer(Context context, Video film) throws java.io.IOException {
        UtubotManager manager = UtubotManager.instance(context);
        VideoMeta meta = UtubotMeta.from(film);

        if (!manager.getSettings().isConfigured() || meta == null || meta.film == null) {
            return 0;
        }

        return manager.newClient().askAutoCuts(film.videoId, meta);
    }

    /** True when the Trailer switch is on and the TV is connected to a server */
    public static boolean enabled(Context context) {
        UtubotSettings settings = UtubotSettings.instance(context);

        return settings.isConfigured() && settings.isAutoTrailerEnabled();
    }
}
