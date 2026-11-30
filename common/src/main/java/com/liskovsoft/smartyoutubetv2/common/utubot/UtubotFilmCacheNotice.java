package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;

import com.liskovsoft.sharedutils.helpers.MessageHelpers;
import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.manager.PlayerEngine;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.UiOptionItem;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.AppDialogPresenter;
import com.liskovsoft.smartyoutubetv2.common.utubot.cache.FilmCache;
import com.liskovsoft.smartyoutubetv2.common.utubot.cache.FilmCacheEta;
import com.liskovsoft.smartyoutubetv2.common.utubot.cache.FilmCacheSession;
import com.liskovsoft.smartyoutubetv2.common.utubot.cache.FilmCacheText;

/**
 * What the viewer is told when a film stalls and the disk cache is on: the cached share and, instead of "pick a smaller stream", how
 * long to wait until it plays smoothly at the measured speed, with a "Wait and play" button.
 */
public final class UtubotFilmCacheNotice {
    private UtubotFilmCacheNotice() {
    }

    /** @return true when the notice was shown; false when there is no cache session (the caller says what it said before) */
    public static boolean onStall(Context context, PlayerEngine player) {
        FilmCacheSession session = FilmCache.instance(context).session();

        if (session == null || player == null) {
            return false;
        }

        FilmCacheSession.Status status = session.status();

        if (status.waitSeconds == FilmCacheEta.UNKNOWN) {
            MessageHelpers.showLongMessage(context, context.getString(R.string.utubot_film_cache_stall_measuring, status.cachedPercent));
        } else if (status.waitSeconds == 0) {
            MessageHelpers.showLongMessage(context, context.getString(R.string.utubot_film_cache_stall_smooth, status.cachedPercent,
                    FilmCacheText.speed(context, status.speedBytesPerSec)));
        } else if (!session.isWaiting()) {
            showWait(context, player, status);
        }

        return true;
    }

    private static void showWait(Context context, PlayerEngine player, FilmCacheSession.Status status) {
        String message = context.getString(R.string.utubot_film_cache_stall_wait, FilmCacheEta.minutes(status.waitSeconds), status.cachedPercent,
                FilmCacheText.speed(context, status.speedBytesPerSec));
        AppDialogPresenter dialog = AppDialogPresenter.instance(context);
        dialog.appendSingleButton(UiOptionItem.from(context.getString(R.string.utubot_film_cache_wait_and_play), option -> {
            dialog.closeDialog();
            UtubotFilmCacheController.waitAndPlay(context, player);
        }));
        dialog.appendSingleButton(UiOptionItem.from(context.getString(R.string.utubot_film_cache_keep_trying), option -> dialog.closeDialog()));
        dialog.showDialog(message);
    }
}
