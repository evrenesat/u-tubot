package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;

import com.liskovsoft.googlecommon.common.helpers.ServiceHelper;
import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.BrowseSection;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.VideoGroup;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.ShelfGroup;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.ShelfList;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.ShelfState;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.ShelfVideo;

import java.util.ArrayList;
import java.util.List;

/**
 * The TV's Later section: the videos of the user's slow pipeline in one grid, waiting first, then processing, then the ready
 * results. A tile says where its work stands under the title; a ready tile also says which results it has.
 */
public final class UtubotLaterSection {
    /** A reserved sidebar id, past the Inbox section (27) and the Films section (28) (MediaGroup is a pinned sibling repo) */
    public static final int ID = 29;
    /** The backend's default count of videos across the groups (ai/CONTRACT.md, GET /v1/shelf) */
    public static final int LIMIT = 50;
    private static final String SECONDARY_DELIM = " \u00b7 ";
    private static final String RESULT_DELIM = ", ";

    private UtubotLaterSection() {
    }

    /**
     * The section's tiles from the answer of {@code GET /v1/shelf}: the waiting, processing and ready groups in that order
     */
    public static VideoGroup toGroup(Context context, BrowseSection section, ShelfList list) {
        List<Video> videos = new ArrayList<>();

        if (list != null) {
            for (ShelfGroup group : list.groups) {
                if (group == null) {
                    continue;
                }

                for (ShelfVideo item : group.videos) {
                    if (item != null && item.videoId != null) {
                        videos.add(toVideo(context, item, group.state));
                    }
                }
            }
        }

        VideoGroup group = VideoGroup.from(videos, section, -1);
        group.setAction(VideoGroup.ACTION_REPLACE);
        group.setId(group.hashCode());
        group.setTitle(section != null ? section.getTitle() : context.getString(R.string.utubot_later_title));

        return group;
    }

    /**
     * A tile of the video: its id, title and thumbnail, its state under the title. The endpoint sends no channel, so the tile has none.
     */
    public static Video toVideo(Context context, ShelfVideo item, String groupState) {
        Video video = new Video();
        video.videoId = item.videoId;
        video.title = item.title != null ? item.title : item.videoId;
        video.cardImageUrl = item.thumbnail;
        video.secondTitle = stateText(context, item, groupState);
        video.shelfState = item.state != null ? item.state : groupState;
        video.shelfSummary = item.summary;
        video.shelfCaptions = item.captions;
        video.shelfCuts = item.cuts;
        video.shelfResearch = item.research;
        if (item.durationS != UtubotModels.UNKNOWN) {
            video.badge = ServiceHelper.millisToTimeText(item.durationS * 1000);
        }

        return video;
    }

    /**
     * Where the video's work stands under the title: "Waiting", "Processing · 40%", "Ready · Summary, HQ captions, Director's cut"
     */
    public static String stateText(Context context, ShelfVideo item, String groupState) {
        String state = item != null && item.state != null ? item.state : groupState;

        switch (state) {
            case ShelfState.PROCESSING:
                return item != null && item.progress > 0
                        ? context.getString(R.string.utubot_later_processing) + SECONDARY_DELIM
                                + context.getString(R.string.utubot_later_progress, Math.min(100, Math.round(item.progress * 100)))
                        : context.getString(R.string.utubot_later_processing);
            case ShelfState.READY:
                List<String> results = resultLabels(context, item);
                return results.isEmpty()
                        ? context.getString(R.string.utubot_later_ready)
                        : context.getString(R.string.utubot_later_ready) + SECONDARY_DELIM + String.join(RESULT_DELIM, results);
            case ShelfState.WAITING:
                return context.getString(R.string.utubot_later_waiting);
            default:
                return state != null ? state : context.getString(R.string.utubot_later_waiting);
        }
    }

    private static List<String> resultLabels(Context context, ShelfVideo item) {
        List<String> results = new ArrayList<>();

        if (item != null) {
            if (item.summary) {
                results.add(context.getString(R.string.utubot_summary));
            }
            if (item.captions) {
                results.add(context.getString(R.string.utubot_captions));
            }
            if (item.cuts) {
                results.add(context.getString(R.string.utubot_cut));
            }
            if (item.research) {
                results.add(context.getString(R.string.utubot_research));
            }
        }

        return results;
    }
}
