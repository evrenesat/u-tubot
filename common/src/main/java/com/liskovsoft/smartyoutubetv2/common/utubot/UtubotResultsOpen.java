package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;

import androidx.annotation.Nullable;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.BrowseSection;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.VideoGroup;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.PlaybackPresenter;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.InboxKind;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.ShelfState;

/**
 * Opening a tile of the merged Results section (UTB-1083): the tile is a video with its results, so the open takes the newest
 * result the video has. A summary or a research result shows over the screen the tile is on, like the Inbox's (u-tubot #160); a
 * cut or a caption result opens the video, and the player applies or offers the ready cut and selects the ready HQ captions (as
 * at any video start, like the Processed section); a video whose work is still running plays normally, so the work carries on.
 */
public final class UtubotResultsOpen {
    public interface Player {
        void openVideo(Video video);
    }

    private UtubotResultsOpen() {
    }

    /**
     * Whether the card is one of the Results section's tiles: its group carries the section, also on a cached replay
     */
    public static boolean isResult(@Nullable Video item) {
        VideoGroup group = item != null ? item.getGroup() : null;
        BrowseSection section = group != null ? group.getSection() : null;

        return section != null && section.getId() == UtubotResultsSection.ID;
    }

    /**
     * The open of a tile with its carried result (see {@link UtubotResultsSection#toVideo})
     */
    public static void open(@Nullable Video video, @Nullable Player player) {
        if (video == null || video.videoId == null || player == null) {
            return;
        }

        // The newest inbox result decides: a summary or a research answer shows over the screen, a cut or a caption opens the video
        String kind = video.inboxKind;

        if (InboxKind.SUMMARY.equals(kind)) {
            UtubotUiHost.request(UtubotOpenRequests.Kind.SUMMARY, video);
            return;
        }

        if (InboxKind.RESEARCH.equals(kind)) {
            UtubotUiHost.request(UtubotOpenRequests.Kind.ANSWER, video);
            return;
        }

        // No inbox result: the shelf's state decides. A video still waiting or processing plays normally, so its work carries on.
        if (kind == null && ShelfState.PROCESSING.equals(video.shelfState)) {
            player.openVideo(video);
            return;
        }

        if (kind == null && video.shelfCaptions) {
            // The ready HQ captions are selected, like the Processed and Inbox sections.
            UtubotCaptionsOpen.request(video.videoId);
        }

        player.openVideo(video);
    }

    public static void open(Context context, Video video) {
        // A film's id names a release, not a YouTube video: it plays in the film player (the server's facts are saved first)
        if (video != null && UtubotFilmCutOpen.route(context, video.videoId, video.getTitle(), video.releaseFacts)) {
            return;
        }

        rememberResultOpen(context, video);
        open(video, PlaybackPresenter.instance(context)::openVideo);
    }

    /**
     * A cut or a caption result of the Results section remembers the position the viewer is navigating from (u-tubot #270): the
     * player's next/previous step between the results. A summary or a research result shows over the screen, not a playing video,
     * so it records nothing.
     */
    private static void rememberResultOpen(Context context, @Nullable Video video) {
        String kind = video != null ? video.inboxKind : null;

        if (video == null || video.videoId == null) {
            return;
        }

        if (!InboxKind.CUT.equals(kind) && !InboxKind.CAPTIONS.equals(kind)) {
            return;
        }

        UtubotManager.instance(context).rememberInboxOpen(video);
    }
}