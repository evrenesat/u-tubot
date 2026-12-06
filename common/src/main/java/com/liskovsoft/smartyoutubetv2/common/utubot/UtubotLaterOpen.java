package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;

import androidx.annotation.Nullable;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.BrowseSection;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.VideoGroup;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.PlaybackPresenter;

/**
 * Opening a tile of the Later section: the video plays, and its slow work carries on meanwhile. The section holds only waiting and
 * processing videos, so a tile never opens a result; the ready results are opened from the Inbox and Processed.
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
     * The open of a tile: the video plays
     */
    public static void open(@Nullable Video video, @Nullable Player player) {
        if (video == null || video.videoId == null || player == null) {
            return;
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
