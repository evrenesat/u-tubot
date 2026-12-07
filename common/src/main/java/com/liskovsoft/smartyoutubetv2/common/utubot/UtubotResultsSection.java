package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;

import com.liskovsoft.googlecommon.common.helpers.ServiceHelper;
import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.BrowseSection;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.VideoGroup;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.InboxItem;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.InboxKind;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.InboxList;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.ProcessedItem;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.ProcessedList;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.ResultsFeed;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.ShelfGroup;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.ShelfList;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.ShelfVideo;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * The TV's Results section (UTB-1083): the Inbox, the Later shelf and the Processed videos merged into one section, one tile per
 * video with its results listed inside, newest first, unread marked. The three backend lists ({@code GET /v1/inbox},
 * {@code GET /v1/shelf} and {@code GET /v1/processed}) stay; the merge happens here, client-side, by video. A filter row
 * (All, Unread, Later, Cuts, Captions, Research) narrows the tiles.
 */
public final class UtubotResultsSection {
    /** The Results section keeps the Inbox's reserved sidebar id (27), so a saved sidebar and the start-section setting follow */
    public static final int ID = UtubotInboxSection.ID;
    /** The backend's default count of items (ai/CONTRACT.md, GET /v1/inbox, /v1/shelf, /v1/processed) */
    public static final int LIMIT = 50;

    /** The filter row: All, Unread, Later, Cuts, Captions, Research (the owner's order) */
    public static final int FILTER_ALL = 0;
    public static final int FILTER_UNREAD = 1;
    public static final int FILTER_LATER = 2;
    public static final int FILTER_CUTS = 3;
    public static final int FILTER_CAPTIONS = 4;
    public static final int FILTER_RESEARCH = 5;
    public static final int FILTER_COUNT = 6;

    private static final String PART_DELIM = " " + Video.TERTIARY_TEXT_DELIM + " ";

    private UtubotResultsSection() {
    }

    /**
     * The section's tiles from the merged feed: one tile per video, newest first, with the video's results listed inside. The
     * inbox results of a video come first (newest first, as the backend lists them), then the shelf's state, then the processed
     * line. A video the feed doesn't carry is not shown.
     */
    public static VideoGroup toGroup(Context context, BrowseSection section, ResultsFeed feed, int filter) {
        List<Video> videos = merge(context, feed, filter);

        VideoGroup group = VideoGroup.from(videos, section, -1);
        group.setAction(VideoGroup.ACTION_REPLACE);
        group.setId(group.hashCode());
        group.setTitle(section != null ? section.getTitle() : context.getString(R.string.utubot_results_title));

        return group;
    }

    /**
     * The merged tiles: one per video, in the feed's newest-first order. A video in the inbox and the processed feed is one tile.
     */
    public static List<Video> merge(Context context, ResultsFeed feed, int filter) {
        Map<String, Tile> tiles = new LinkedHashMap<>();

        InboxList inbox = feed != null && feed.inbox != null ? feed.inbox : new InboxList();
        ShelfList shelf = feed != null && feed.shelf != null ? feed.shelf : new ShelfList();
        ProcessedList processed = feed != null && feed.processed != null ? feed.processed : new ProcessedList();

        // The inbox first: its results are the newest, and a video only there gets its tile from them
        for (InboxItem item : inbox.items) {
            if (item == null || item.videoId == null) {
                continue;
            }

            Tile tile = tiles.get(item.videoId);

            if (tile == null) {
                tile = new Tile(item.videoId);
                tiles.put(item.videoId, tile);
            }

            tile.inbox.add(item);

            if (!item.isRead()) {
                tile.unread++;
            }
        }

        // The shelf: the video's state in the slow pipeline (waiting, processing or ready with its results)
        for (ShelfGroup group : shelf.groups) {
            if (group == null) {
                continue;
            }

            for (ShelfVideo item : group.videos) {
                if (item == null || item.videoId == null) {
                    continue;
                }

                Tile tile = tiles.get(item.videoId);

                if (tile == null) {
                    tile = new Tile(item.videoId);
                    tiles.put(item.videoId, tile);
                }

                tile.shelf = item;
                tile.shelfState = item.state != null ? item.state : group.state;
            }
        }

        // The processed feed: what was processed, newest last change first
        for (ProcessedItem item : processed.videos) {
            if (item == null || item.videoId == null) {
                continue;
            }

            Tile tile = tiles.get(item.videoId);

            if (tile == null) {
                tile = new Tile(item.videoId);
                tiles.put(item.videoId, tile);
            }

            tile.processed = item;
        }

        List<Video> videos = new ArrayList<>();

        for (Tile tile : tiles.values()) {
            if (!matches(tile, filter)) {
                continue;
            }

            videos.add(toVideo(context, tile));
        }

        return videos;
    }

    /**
     * The filter row's labels, in the owner's order: All, Unread, Later, Cuts, Captions, Research
     */
    public static List<String> filters(Context context) {
        return Arrays.asList(
                context.getString(R.string.utubot_results_filter_all),
                context.getString(R.string.utubot_results_filter_unread),
                context.getString(R.string.utubot_results_filter_later),
                context.getString(R.string.utubot_results_filter_cuts),
                context.getString(R.string.utubot_results_filter_captions),
                context.getString(R.string.utubot_results_filter_research));
    }

    /**
     * Whether the tile has a result the viewer hasn't read (see the tile's unread count)
     */
    public static boolean isUnread(Video video) {
        return video != null && video.resultsUnread > 0;
    }

    /**
     * One merged tile: the video's inbox results, its shelf state and its processed entry, with the newest result's title and
     * thumbnail for the tile itself.
     */
    private static final class Tile {
        final String videoId;
        final List<InboxItem> inbox = new ArrayList<>();
        ShelfVideo shelf;
        String shelfState;
        ProcessedItem processed;
        int unread;

        Tile(String videoId) {
            this.videoId = videoId;
        }

        boolean hasCut() {
            for (InboxItem item : inbox) {
                if (InboxKind.CUT.equals(item.kind)) {
                    return true;
                }
            }

            return shelf != null && shelf.cuts
                    || processed != null && processed.cuts != null && !processed.cuts.isEmpty();
        }

        boolean hasCaptions() {
            for (InboxItem item : inbox) {
                if (InboxKind.CAPTIONS.equals(item.kind)) {
                    return true;
                }
            }

            return shelf != null && shelf.captions
                    || processed != null && processed.captions != null && !processed.captions.isEmpty();
        }

        boolean hasResearch() {
            for (InboxItem item : inbox) {
                if (InboxKind.RESEARCH.equals(item.kind)) {
                    return true;
                }
            }

            return shelf != null && shelf.research;
        }

        boolean isOnShelf() {
            return shelf != null;
        }
    }

    private static boolean matches(Tile tile, int filter) {
        switch (filter) {
            case FILTER_UNREAD:
                return tile.unread > 0;
            case FILTER_LATER:
                return tile.isOnShelf();
            case FILTER_CUTS:
                return tile.hasCut();
            case FILTER_CAPTIONS:
                return tile.hasCaptions();
            case FILTER_RESEARCH:
                return tile.hasResearch();
            case FILTER_ALL:
            default:
                return true;
        }
    }

    /**
     * A tile of the video: its id, title and thumbnail from the newest result that carries them, the video's results listed
     * inside under the title, and the length as the badge when known.
     */
    private static Video toVideo(Context context, Tile tile) {
        Video video = new Video();
        video.videoId = tile.videoId;

        String title = null;
        String thumbnail = null;

        for (InboxItem item : tile.inbox) {
            if (title == null && item.title != null) {
                title = item.title;
            }

            if (thumbnail == null && item.thumbnail != null) {
                thumbnail = item.thumbnail;
            }
        }

        if (title == null && tile.shelf != null) {
            title = tile.shelf.title;
        }

        if (thumbnail == null && tile.shelf != null) {
            thumbnail = tile.shelf.thumbnail;
        }

        if (title == null && tile.processed != null) {
            title = tile.processed.title;
        }

        if (thumbnail == null && tile.processed != null) {
            thumbnail = tile.processed.thumbnail;
        }

        video.title = title != null ? title : tile.videoId;
        video.cardImageUrl = thumbnail;
        video.secondTitle = resultsText(context, tile);
        video.resultsUnread = tile.unread;
        video.releaseFacts = tile.processed != null ? tile.processed.film : null;

        // The newest inbox result's length, else the shelf's, else the processed entry's
        long length = UtubotModels.UNKNOWN;

        for (InboxItem item : tile.inbox) {
            if (item.lengthS != UtubotModels.UNKNOWN && item.lengthS > 0) {
                length = item.lengthS;
                break;
            }
        }

        if (length == UtubotModels.UNKNOWN && tile.shelf != null && tile.shelf.durationS != UtubotModels.UNKNOWN) {
            length = tile.shelf.durationS;
        }

        if (length == UtubotModels.UNKNOWN && tile.processed != null && tile.processed.durationSec != UtubotModels.UNKNOWN) {
            length = tile.processed.durationSec;
        }

        if (length != UtubotModels.UNKNOWN) {
            video.badge = ServiceHelper.millisToTimeText(length * 1000);
        }

        // The newest inbox result, for the open (see UtubotResultsOpen)
        if (!tile.inbox.isEmpty()) {
            InboxItem newest = tile.inbox.get(0);
            video.inboxKind = newest.kind;
            video.inboxId = newest.id;
        }

        if (tile.shelf != null) {
            video.shelfState = tile.shelfState;
            video.shelfSummary = tile.shelf.summary;
            video.shelfCaptions = tile.shelf.captions;
            video.shelfCuts = tile.shelf.cuts;
            video.shelfResearch = tile.shelf.research;
        }

        return video;
    }

    /**
     * What the video has under the title: the inbox results newest first ("Director's cut · Only the demo", "HQ captions · German"),
     * then the shelf's state ("Waiting", "Processing · 40%", "Ready · Summary, HQ captions"), then the processed line ("HQ captions:
     * ready • Cut ready: Only the demo • Summary ready"), and the unread count last when the video has unread results.
     */
    private static String resultsText(Context context, Tile tile) {
        List<String> parts = new ArrayList<>();

        for (InboxItem item : tile.inbox) {
            parts.add(UtubotInboxSection.resultLabel(context, item));
        }

        if (tile.shelf != null) {
            parts.add(UtubotLaterSection.stateText(context, tile.shelf, tile.shelfState));
        }

        if (tile.processed != null) {
            parts.add(UtubotProcessedSection.processedText(context, tile.processed));
        }

        List<String> joined = new ArrayList<>();

        for (String part : parts) {
            if (part != null && !part.trim().isEmpty()) {
                joined.add(part);
            }
        }

        if (tile.unread > 0) {
            joined.add(context.getString(R.string.utubot_results_unread, tile.unread));
        }

        return String.join(PART_DELIM, joined);
    }
}