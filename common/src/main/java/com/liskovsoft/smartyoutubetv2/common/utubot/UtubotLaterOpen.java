package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;

import androidx.annotation.Nullable;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.BrowseSection;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.VideoGroup;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.PlaybackPresenter;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.ShelfState;

/**
 * Opening a tile of the Later section: a video whose slow work is still running plays normally, so the work carries on and the
 * video can be watched meanwhile. A ready video opens its result where it stands, like an Inbox tile: a summary or a research
 * answer shows over the screen the tile is on, a ready HQ caption is selected, and a ready cut is offered by the player's
 * {@link UtubotCutController} as at any video start. A ready video without a result opens as a normal video.
 */
public final class UtubotLaterOpen {
    public interface Player {
        void openVideo(Video video);
    }

    private UtubotLaterOpen() {
    }

    /**
     * Whether the card is one of the Later section's tiles: its group carries the section, also on a cached replay
     */
    public static boolean isLater(@Nullable Video item) {
        VideoGroup group = item != null ? item.getGroup() : null;
        BrowseSection section = group != null ? group.getSection() : null;

        return section != null && section.getId() == UtubotLaterSection.ID;
    }

    /**
     * The open of a tile with its carried result flags (see {@link UtubotLaterSection#toVideo})
     */
    public static void open(@Nullable Video video, @Nullable Player player) {
        if (video == null || video.videoId == null || player == null) {
            return;
        }

        if (!ShelfState.READY.equals(video.shelfState)) {
            player.openVideo(video);
            return;
        }

        if (video.shelfSummary) {
            UtubotUiHost.request(UtubotOpenRequests.Kind.SUMMARY, video);
            return;
        }

        if (video.shelfResearch) {
            UtubotUiHost.request(UtubotOpenRequests.Kind.ANSWER, video);
            return;
        }

        if (video.shelfCaptions) {
            // The ready HQ captions are selected, like the Processed and Inbox sections.
            UtubotCaptionsOpen.request(video.videoId);
        }

        player.openVideo(video);
    }

    public static void open(Context context, Video video) {
        // A film's id names a release, not a YouTube video: it plays in the film player (the server's facts are saved first)
        if (video != null && UtubotFilmCutOpen.route(context, video.videoId, video.getTitle(), null)) {
            return;
        }

        open(video, PlaybackPresenter.instance(context)::openVideo);
    }
}
