package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;

import com.liskovsoft.sharedutils.helpers.MessageHelpers;
import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.CutRequest;

/**
 * What the app does when the outbox hears from the backend (main thread): a delivered request joins the usual cut-ready notices, a
 * refused one is said once; an open cut picker draws the new state of its row.
 */
final class UtubotCutOutboxEvents {
    private UtubotCutOutboxEvents() {
    }

    static void delivered(Context context, UtubotCutOutbox.Item item, CutRequest request) {
        UtubotManager.instance(context).cutRequested(item.videoId, request.id, request.state);

        if (UtubotCutWatcher.isPending(request.state)) {
            UtubotCutNotices.instance(context).ordered(request.id, item.videoId, item.title);
        }

        redrawPicker(context, item.videoId);
    }

    static void refused(Context context, UtubotCutOutbox.Item item, String reason) {
        MessageHelpers.showLongMessage(context, context.getString(R.string.utubot_cut_failed, reason));
        redrawPicker(context, item.videoId);
    }

    private static void redrawPicker(Context context, String videoId) {
        if (UtubotMenu.isCutsMenuOpen(videoId)) {
            UtubotMenu.refresh(context, videoId);
        }
    }
}
