package com.liskovsoft.smartyoutubetv2.common.utubot;

import com.liskovsoft.sharedutils.helpers.MessageHelpers;
import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.BasePlayerController;
import com.liskovsoft.smartyoutubetv2.common.utils.Utils;
import com.liskovsoft.smartyoutubetv2.common.utubot.cache.FilmCache;
import com.liskovsoft.smartyoutubetv2.common.utubot.cache.FilmCacheEta;
import com.liskovsoft.smartyoutubetv2.common.utubot.cache.FilmCacheSession;
import com.liskovsoft.smartyoutubetv2.common.utubot.cache.FilmCacheStatusPush;
import com.liskovsoft.smartyoutubetv2.common.utubot.cache.FilmCacheText;

/**
 * The film disk cache next to the player: once a second it tells the cache session where the playback is and how full the buffer is
 * (the downloader's gate), shows the cached share and download speed after the subtitle line, writes the cache line of the player
 * log, and ends a "Wait and play" when the rest plays smoothly.
 */
public class UtubotFilmCacheController extends BasePlayerController {
    private static final long TICK_MS = 1_000;
    /** The numbers are looked up in the cache's index: every second tick */
    private static final int STATUS_EVERY_TICKS = 2;
    /** A wait that is this close to done ends */
    private static final long WAIT_DONE_SECONDS = 3;
    private final Runnable mTick = this::tick;
    private int mTicks;
    private FilmCacheSession.Status mStatus;
    private final FilmCacheStatusPush mStatusPush = new FilmCacheStatusPush();

    @Override
    public void onSourceChanged(Video item) {
        Utils.removeCallbacks(mTick); // the session of this source was made by the player's source factory just before
        mStatusPush.reset();

        if (item != null && item.isFilm() && FilmCache.instance(getContext()).session() != null) {
            mTicks = 0;
            Utils.postDelayed(mTick, TICK_MS);
        }
    }

    @Override
    public void onNewVideo(Video item) {
        stop();
    }

    @Override
    public void onPlay() {
        FilmCacheSession session = FilmCache.instance(getContext()).session();

        if (session != null && session.isWaiting() && getPlayer() != null && getPlayer().getPlayWhenReady()) {
            session.stopWaiting(); // the viewer pressed play
        }
    }

    @Override
    public void onEngineReleased() {
        stop();
    }

    @Override
    public void onFinish() {
        stop();
    }

    private void stop() {
        Utils.removeCallbacks(mTick);
        FilmCache.instance(getContext()).closeSession();
        mStatus = null;
        mStatusPush.reset();

        if (getPlayer() != null) {
            getPlayer().setCacheStatus(null);
        }
    }

    private void tick() {
        FilmCacheSession session = FilmCache.instance(getContext()).session();

        if (session == null || getPlayer() == null) {
            return;
        }

        session.update(getPlayer().getPositionMs(), getPlayer().getDurationMs(), getPlayer().getBufferedPositionMs(), getPlayer().getPlayWhenReady());

        if (mTicks++ % STATUS_EVERY_TICKS == 0) {
            mStatus = session.status();
            String osd = FilmCacheText.osd(getContext(), mStatus);

            if (mStatusPush.push(osd, System.currentTimeMillis())) {
                getPlayer().setCacheStatus(osd);
            }

            if (session.isWaiting() && mStatus.waitSeconds != FilmCacheEta.UNKNOWN && mStatus.waitSeconds <= WAIT_DONE_SECONDS) {
                session.stopWaiting();
                getPlayer().setPlayWhenReady(true);
            }

            if (UtubotPlayerLog.isEnabled()) {
                String line = session.logLine(System.currentTimeMillis());

                if (line != null) {
                    UtubotPlayerLog.event("film.cache", line);
                }
            }
        }

        Utils.postDelayed(mTick, TICK_MS);
    }

    /** "Wait and play": the playback pauses, the cache gets the link, and the film plays on its own when it can play smoothly */
    public static void waitAndPlay(android.content.Context context, com.liskovsoft.smartyoutubetv2.common.app.models.playback.manager.PlayerEngine player) {
        FilmCacheSession session = FilmCache.instance(context).session();

        if (session == null || player == null) {
            return;
        }

        FilmCacheSession.Status status = session.status();
        session.startWaiting();
        player.setPlayWhenReady(false);

        if (status.waitSeconds > 0) {
            MessageHelpers.showLongMessage(context, context.getString(R.string.utubot_film_cache_waiting_started, FilmCacheEta.minutes(status.waitSeconds)));
        }
    }
}
