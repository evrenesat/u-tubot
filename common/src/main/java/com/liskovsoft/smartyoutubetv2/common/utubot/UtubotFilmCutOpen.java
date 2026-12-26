package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;

import androidx.annotation.Nullable;

import com.liskovsoft.sharedutils.helpers.MessageHelpers;
import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.UiOptionItem;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.AppDialogPresenter;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.PlaybackPresenter;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmReleases.Facts;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.Cut;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.ProcessedItem;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.ProcessedList;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotRealDebridClient.Stream;

import java.util.List;
import java.util.concurrent.Executor;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

import io.reactivex.android.schedulers.AndroidSchedulers;

/**
 * Plays a ready cut of a film. A film's backend id names a release, not a YouTube video: opening a cut by that id made a plain
 * {@code Video} that the YouTube player cannot load. Every way to play a film cut (the cut picker of a list, the ready-cut notice, the
 * phone inbox) comes here: the film is opened in the film player on the stream whose file name and size are the cut's release key,
 * with the cut applied as it opens. A release the add-on no longer offers is said plainly, with "Rebuild for the current stream".
 */
public final class UtubotFilmCutOpen {
    private static final ExecutorService IO = Executors.newFixedThreadPool(2);

    /** The streams of the title that the add-on offers now, in the list's order */
    public interface StreamSource {
        List<Stream> streams(Facts facts) throws Exception;
    }

    /** Where the film player is opened and the cut handed over; the real one is the playback presenter */
    public interface Player {
        void open(Video film, @Nullable Cut cut);
    }

    public interface Outcome {
        /** The add-on no longer offers this release */
        void missing(Facts facts);

        void failed(Facts facts, Exception error);
    }

    private UtubotFilmCutOpen() {
    }

    /** Whether a backend id is a film release this TV knows */
    public static boolean isKnownRelease(Context context, @Nullable String videoId) {
        return new UtubotFilmReleases(context).find(videoId) != null;
    }

    /** Where a backend id goes: the film player, or a message; false from {@link #route} means a YouTube video */
    public interface Router {
        void film(String videoId, @Nullable String title);

        void filmUnknown();
    }

    /**
     * A backend id is a YouTube video or a film release, and a film id must never reach the YouTube player ("This video is
     * unavailable"). Facts the server states are saved first, so the film opens on a TV that never asked for the cut. A known release opens
     * as a film; a film-shaped id with no facts is said plainly; anything else is a YouTube video (false).
     */
    static boolean route(Context context, @Nullable String videoId, @Nullable String title, @Nullable Facts stated, Router router) {
        if (videoId == null) {
            return false;
        }

        UtubotFilmReleases releases = new UtubotFilmReleases(context);

        if (releases.find(videoId) == null && stated != null) {
            releases.remember(stated, System.currentTimeMillis());
        }

        if (releases.find(videoId) != null) {
            router.film(videoId, title);
            return true;
        }

        if (looksLikeFilmId(videoId)) {
            router.filmUnknown();
            return true;
        }

        return false;
    }

    /** {@link #route} with the real film player and message; true when the id was taken here */
    public static boolean route(Context context, @Nullable String videoId, @Nullable String title, @Nullable Facts stated) {
        return route(context, videoId, title, stated, new Router() {
            @Override
            public void film(String id, @Nullable String name) {
                openRelease(context, id, name);
            }

            @Override
            public void filmUnknown() {
                askServerForFacts(context, videoId, title);
            }
        });
    }

    /**
     * A film id this TV holds no facts for (a replayed card of an older build, a notice about a cut asked elsewhere): the server's
     * Processed list has them, so the film opens from there; the message only when the server does not know the release either.
     */
    private static void askServerForFacts(Context context, String videoId, @Nullable String title) {
        UtubotManager.instance(context).processedObserve(UtubotProcessedSection.LIMIT)
                .observeOn(AndroidSchedulers.mainThread())
                .subscribe(list -> {
                    Facts facts = factsIn(list, videoId);

                    if (facts == null) {
                        sayOpenFromFilms(context);
                        return;
                    }

                    new UtubotFilmReleases(context).remember(facts, System.currentTimeMillis());
                    openRelease(context, videoId, title);
                }, error -> sayOpenFromFilms(context));
    }

    /** The facts the server lists for a release in its Processed answer, or null */
    @Nullable
    static Facts factsIn(@Nullable ProcessedList list, @Nullable String videoId) {
        if (list == null || videoId == null) {
            return null;
        }

        for (ProcessedItem item : list.videos) {
            if (item != null && videoId.equals(item.videoId) && item.film != null) {
                return item.film;
            }
        }

        return null;
    }

    private static void sayOpenFromFilms(Context context) {
        MessageHelpers.showLongMessage(context, context.getString(R.string.utubot_cut_film_open_from_films));
    }

    /** A film id as the backend derives it: {@code f} and ten hex digits; a YouTube id of that shape is a one in 10^8 chance */
    public static boolean looksLikeFilmId(@Nullable String videoId) {
        if (videoId == null || videoId.length() != UtubotFilmPlay.VIDEO_ID_PREFIX.length() + UtubotFilmPlay.VIDEO_ID_HEX_CHARS
                || !videoId.startsWith(UtubotFilmPlay.VIDEO_ID_PREFIX)) {
            return false;
        }

        for (int i = UtubotFilmPlay.VIDEO_ID_PREFIX.length(); i < videoId.length(); i++) {
            if (Character.digit(videoId.charAt(i), 16) < 0 || Character.isUpperCase(videoId.charAt(i))) {
                return false;
            }
        }

        return true;
    }

    /**
     * The release's film on its own stream, or null when the stream is not on offer; pure, so the entry points are tested with a list.
     */
    @Nullable
    public static Video videoFor(Facts facts, List<Stream> offered, long startMs) {
        Stream stream = UtubotFilmStreamPick.release(offered, facts.releaseKey());

        return stream == null ? null : Video.fromFilm(facts.filmFor(stream, startMs));
    }

    /**
     * Opens the cut's film. {@code film} is the film video of the screen that asks when it already carries its stream (the details page);
     * otherwise the release's stream is looked up again by its key. Runs the lookup off the main thread.
     */
    public static void open(Context context, Cut cut, @Nullable Video film, @Nullable String title) {
        open(context, cut.videoId, cut, film, title);
    }

    /** The same for a release without its cut at hand (an inbox tile): the player offers the ready cut as it does for any video */
    public static void openRelease(Context context, String videoId, @Nullable String title) {
        open(context, videoId, null, null, title);
    }

    private static void open(Context context, String videoId, @Nullable Cut cut, @Nullable Video film, @Nullable String title) {
        UtubotSettings settings = UtubotSettings.instance(context);
        UtubotFilmReleases releases = new UtubotFilmReleases(context);
        UtubotFilmsProgress progress = new UtubotFilmsProgress(context);
        Executor main = command -> AndroidSchedulers.mainThread().scheduleDirect(command);
        StreamSource source = facts -> new UtubotRealDebridClient(settings.getFilmsAddonUrl(), settings.getFilmsRealDebridToken())
                .streamsWithUncachedFallback(facts.type, facts.progressId, settings.getFilmsFewStreams());

        open(videoId, releases.find(videoId), cut, film, source, IO, main, (video, c) -> {
            UtubotCutController controller = PlaybackPresenter.instance(context).getController(UtubotCutController.class);

            if (controller != null && c != null) {
                controller.applyOnOpen(c);
            }

            PlaybackPresenter.instance(context).openVideo(video);
        }, new Outcome() {
            @Override
            public void missing(Facts facts) {
                offerRebuild(context, facts, cut, title);
            }

            @Override
            public void failed(Facts facts, Exception error) {
                UtubotFilmLog.failed("cut streams", null, error);
                MessageHelpers.showLongMessage(context, context.getString(UtubotFilmLog.messageFor(error, R.string.utubot_cut_film_streams_failed)));
            }
        }, progress);
    }

    static void open(String videoId, @Nullable Facts facts, @Nullable Cut cut, @Nullable Video film, StreamSource source, Executor io, Executor main, Player player,
                     Outcome outcome, UtubotFilmsProgress progress) {
        if (film != null && film.film != null && film.film.streamUrl != null && !film.film.streamUrl.isEmpty()
                && videoId != null && videoId.equals(film.videoId)) {
            player.open(film, cut); // the screen already holds the release's stream
            return;
        }

        if (facts == null) {
            outcome.failed(null, new IllegalStateException("release unknown"));
            return;
        }

        io.execute(() -> {
            try {
                List<Stream> offered = source.streams(facts);
                UtubotFilmsProgress.Entry entry = progress == null ? null : progress.get(facts.progressId);
                Video video = videoFor(facts, offered, entry == null ? 0 : entry.resumeMs());

                main.execute(() -> {
                    if (video == null) {
                        outcome.missing(facts);
                    } else {
                        player.open(video, cut);
                    }
                });
            } catch (Exception e) {
                main.execute(() -> outcome.failed(facts, e));
            }
        });
    }

    private static void offerRebuild(Context context, Facts facts, @Nullable Cut cut, @Nullable String title) {
        AppDialogPresenter dialog = AppDialogPresenter.instance(context);
        dialog.appendSingleButton(UiOptionItem.from(context.getString(R.string.utubot_cut_film_release_gone)));

        if (cut != null) {
            dialog.appendSingleButton(UiOptionItem.from(context.getString(R.string.utubot_cut_rebuild_current), option -> {
            dialog.closeDialog();
            rebuildForCurrent(context, facts, cut);
        }));
        }

        dialog.appendSingleButton(UiOptionItem.from(context.getString(R.string.utubot_cut_play_no), option -> dialog.closeDialog()));
        dialog.showDialog(title != null && !title.trim().isEmpty() ? title : facts.name);
    }

    /** Builds the same preset for the stream Play would use now, then follows it like any ordered cut */
    private static void rebuildForCurrent(Context context, Facts facts, Cut cut) {
        UtubotSettings settings = UtubotSettings.instance(context);
        UtubotFilmDevice device = new UtubotFilmDevice(context);

        if (cut.presetId == null) {
            MessageHelpers.showLongMessage(context, context.getString(R.string.utubot_cut_film_describe_again));
            return;
        }

        IO.execute(() -> {
            try {
                UtubotRealDebridClient client = new UtubotRealDebridClient(settings.getFilmsAddonUrl(), settings.getFilmsRealDebridToken());
                List<Stream> streams = UtubotRealDebridClient.sortedFor(client.streamsWithUncachedFallback(facts.type, facts.progressId,
                        settings.getFilmsFewStreams()), device,
                        UtubotStreamChoice.runningSecondsFor(0, UtubotRealDebridClient.TYPE_SERIES.equals(facts.type)));
                UtubotRealDebridClient.Pick pick = UtubotFilmStreamPick.resolve(streams, null, client::resolvesTo, null);

                if (pick.refused != null) {
                    throw new UtubotRdRefusal.Refused(pick.refused); // no other stream: Real-Debrid refuses each of them the same way
                }

                if (!pick.playable()) {
                    AndroidSchedulers.mainThread().scheduleDirect(() ->
                            MessageHelpers.showLongMessage(context, context.getString(R.string.utubot_cut_film_none_cached)));
                    return;
                }

                Stream chosen = pick.stream;
                UtubotFilmPlay film = facts.filmFor(chosen, 0);
                long length = UtubotStreamLength.resolve(new UtubotStreamLength.Known(context).get(film.videoId()), chosen.url, 0,
                        UtubotStreamLength.platformProbe());
                film.setReleaseDurationMs(length);
                new UtubotFilmReleases(context).remember(film, System.currentTimeMillis());
                Video video = Video.fromFilm(film);

                AndroidSchedulers.mainThread().scheduleDirect(() -> UtubotMenu.requestRebuild(context, video, cut.presetId));
            } catch (Exception e) {
                UtubotFilmLog.failed("cut rebuild streams", null, e);
                AndroidSchedulers.mainThread().scheduleDirect(() ->
                        MessageHelpers.showLongMessage(context, context.getString(UtubotFilmLog.messageFor(e, R.string.utubot_cut_film_streams_failed))));
            }
        });
    }
}
