package com.liskovsoft.smartyoutubetv2.common.utubot;

import androidx.annotation.Nullable;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.BasePlayerController;

/**
 * The player's next/previous move between the Inbox results (u-tubot #270): the result one step away, in the Inbox's order, opens
 * like any other Inbox result a cut or a caption plays it and a summary or a research result shows over the player. The move is
 * from the position the last result was opened from, and stops at the ends.
 */
public class UtubotInboxNavigationController extends BasePlayerController {
    @Override
    public void onNewVideo(Video item) {
        if (getContext() == null) {
            return;
        }

        UtubotManager manager = UtubotManager.instance(getContext());

        if (item == null || !UtubotInboxNavigation.isInboxTile(item)) {
            // The playback moved to another video: the position the viewer was navigating from is gone, so the next/previous
            // keys must not move a stale one. A manual open of another Inbox result carries its own position (see UtubotInboxOpen).
            manager.clearInboxNavigation();
            return;
        }

        // The playing video is an Inbox result: the next/previous keys step from it, wherever it came from (a manual open, the
        // playback queue, or a next/previous that played it)
        manager.rememberInboxOpen(item);
    }

    @Override
    public void onFinish() {
        if (getContext() != null) {
            UtubotManager.instance(getContext()).clearInboxNavigation();
        }
    }

    @Override
    public boolean onKeyDown(int keyCode) {
        int step = UtubotInboxNavigation.stepOf(keyCode);

        if (step == UtubotInboxNavigation.NONE) {
            return false;
        }

        if (getContext() == null) {
            return false;
        }

        Video landed = UtubotManager.instance(getContext()).stepInboxNavigation(step);

        if (landed == null) {
            return false;
        }

        UtubotInboxOpen.open(getContext(), landed, UtubotInboxSection.primaryResult(landed));

        return true;
    }
}
