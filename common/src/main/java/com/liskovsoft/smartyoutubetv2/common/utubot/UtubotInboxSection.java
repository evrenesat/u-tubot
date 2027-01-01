package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;

import androidx.annotation.Nullable;

import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.BrowseSection;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.VideoGroup;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.InboxItem;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.InboxList;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.InboxPending;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.InboxVideo;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.InboxVideoList;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.InboxKind;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.TimeUnit;

/**
 * The TV's Inbox (u-tubot #160, UTB-3550): one dense row per video, all its results folded inside. The newest result dates and sorts
 * the row; it is unread if any result is unread. Deliberate results (cuts, research, captions) come first, quick summaries sit below
 * in the quieter "also looked at" part and never raise the unread count. Opening a row lists every result in a side panel.
 */
public final class UtubotInboxSection {
    /** A reserved sidebar id, past the Processed section (26) and the MediaGroup.TYPE_... ids (MediaGroup is a pinned sibling repo) */
    public static final int ID = 27;
    /** The backend's default count of videos (ai/CONTRACT.md, GET /v1/inbox/videos) */
    public static final int LIMIT = 50;
    private static final String SECONDARY_DELIM = " \u00b7 ";
    private static final String LIST_DELIM = ", ";
    private static final int SECONDS_PER_MINUTE = 60;
    private static final int SECONDS_PER_HOUR = 3_600;
    private static final int SECONDS_PER_DAY = 86_400;

    private UtubotInboxSection() {
    }

    /**
     * The section's rows from the grouped answer of {@code GET /v1/inbox/videos}: deliberate videos first, summary-only videos
     * below as the quieter "also looked at" part
     */
    public static VideoGroup toGroup(Context context, BrowseSection section, InboxVideoList list) {
        List<Video> videos = new ArrayList<>();

        if (list != null) {
            addTiles(context, list.videos, videos, false);
            addTiles(context, list.alsoLookedAt, videos, true);
        }

        VideoGroup group = VideoGroup.from(videos, section, -1);
        group.setAction(VideoGroup.ACTION_REPLACE);
        group.setId(group.hashCode());
        group.setTitle(section != null ? section.getTitle() : context.getString(R.string.utubot_inbox_title));

        return group;
    }

    private static void addTiles(Context context, List<InboxVideo> tiles, List<Video> videos, boolean alsoLookedAt) {
        if (tiles == null) {
            return;
        }

        for (InboxVideo tile : tiles) {
            if (tile != null && tile.videoId != null) {
                videos.add(toVideo(context, tile, alsoLookedAt));
            }
        }
    }

    /**
     * The old flat answer ({@code GET /v1/inbox}), kept for an older backend: one tile per result
     */
    public static VideoGroup toGroup(Context context, BrowseSection section, InboxList list) {
        List<Video> videos = new ArrayList<>();

        if (list != null) {
            for (InboxItem item : list.items) {
                if (item != null && item.videoId != null) {
                    videos.add(toVideo(context, item));
                }
            }
        }

        VideoGroup group = VideoGroup.from(videos, section, -1);
        group.setAction(VideoGroup.ACTION_REPLACE);
        group.setId(group.hashCode());
        group.setTitle(section != null ? section.getTitle() : context.getString(R.string.utubot_inbox_title));

        return group;
    }

    /**
     * A dense row of the video: its title, thumbnail, channel, length badge and what is ready (with what is still being made)
     */
    public static Video toVideo(Context context, InboxVideo tile) {
        return toVideo(context, tile, false);
    }

    private static Video toVideo(Context context, InboxVideo tile, boolean alsoLookedAt) {
        Video video = new Video();
        video.videoId = tile.videoId;
        video.title = tile.title != null ? tile.title : tile.videoId;
        video.cardImageUrl = tile.thumbnail;
        video.author = tile.channel;
        video.secondTitle = tileLine(context, tile);
        if (tile.lengthS != UtubotModels.UNKNOWN && tile.lengthS > 0) {
            video.badge = formatLength(tile.lengthS);
        }
        video.inboxVideo = tile;
        video.inboxKind = primaryKind(tile);
        video.inboxId = primaryId(tile);
        video.inboxAlsoLookedAt = alsoLookedAt;

        return video;
    }

    /**
     * A tile of one result (the old flat answer): its id, title and thumbnail, what the result is under the title
     */
    public static Video toVideo(Context context, InboxItem item) {
        Video video = new Video();
        video.videoId = item.videoId;
        video.title = item.title != null ? item.title : item.videoId;
        video.cardImageUrl = item.thumbnail;
        video.secondTitle = resultLabel(context, item);
        video.inboxKind = item.kind;
        video.inboxId = item.id;

        return video;
    }

    /**
     * What the row says is ready, with what is still being made: "Your cut: only the interviews · 12 min, 4 summaries · Cut building · 70%"
     */
    public static String tileLine(Context context, InboxVideo tile) {
        String ready = readyText(context, tile);
        String pending = pendingText(context, tile);

        if (pending == null) {
            return ready;
        }

        return ready.isEmpty() ? pending : ready + SECONDARY_DELIM + pending;
    }

    /**
     * What is ready for the video in a few words: "Your cut: only the interviews · 12 min, 4 summaries"
     */
    public static String readyText(Context context, InboxVideo tile) {
        List<String> parts = new ArrayList<>();
        List<InboxItem> cuts = new ArrayList<>();
        int research = 0;
        int captions = 0;
        int summaries = 0;

        if (tile != null && tile.results != null) {
            for (InboxItem item : tile.results) {
                if (item == null) {
                    continue;
                }
                switch (item.kind) {
                    case InboxKind.CUT:
                        cuts.add(item);
                        break;
                    case InboxKind.RESEARCH:
                        research++;
                        break;
                    case InboxKind.CAPTIONS:
                        captions++;
                        break;
                    case InboxKind.SUMMARY:
                        summaries++;
                        break;
                    default:
                        break;
                }
            }
        }

        if (cuts.size() == 1) {
            InboxItem cut = cuts.get(0);
            String label = cut.label != null && !cut.label.trim().isEmpty() ? cut.label.trim() : null;
            if (label != null) {
                String phrase = context.getString(R.string.utubot_inbox_your_cut, label);
                if (cut.lengthS != UtubotModels.UNKNOWN && cut.lengthS > 0) {
                    phrase = phrase + SECONDARY_DELIM + formatLengthWords(cut.lengthS);
                }
                parts.add(phrase);
            } else {
                parts.add(context.getString(R.string.utubot_inbox_one_cut));
            }
        } else if (cuts.size() > 1) {
            parts.add(context.getString(R.string.utubot_inbox_cuts_count, cuts.size()));
        }

        if (research > 0) {
            parts.add(context.getString(R.string.utubot_research));
        }

        if (captions > 0) {
            parts.add(context.getString(R.string.utubot_captions));
        }

        if (summaries > 0) {
            parts.add(summaries == 1
                    ? context.getString(R.string.utubot_inbox_one_summary)
                    : context.getString(R.string.utubot_inbox_summaries_count, summaries));
        }

        return String.join(LIST_DELIM, parts);
    }

    /**
     * What is still being made with its progress: "Cut building: only the interviews · 70%, HQ captions waiting"
     */
    @Nullable
    public static String pendingText(Context context, InboxVideo tile) {
        if (tile == null || tile.pending == null || tile.pending.isEmpty()) {
            return null;
        }

        List<String> parts = new ArrayList<>();

        for (InboxPending pending : tile.pending) {
            if (pending == null) {
                continue;
            }

            String kind = pendingKind(context, pending.kind);
            boolean processing = "processing".equals(pending.state);
            int percent = Math.min(100, Math.round(pending.progress * 100));
            String label = pending.label != null && !pending.label.trim().isEmpty() ? pending.label.trim() : null;

            if (processing) {
                parts.add(label != null && InboxKind.CUT.equals(pending.kind)
                        ? context.getString(R.string.utubot_inbox_pending_building_label, kind, label, percent)
                        : context.getString(R.string.utubot_inbox_pending_building, kind, percent));
            } else {
                parts.add(label != null && InboxKind.CUT.equals(pending.kind)
                        ? context.getString(R.string.utubot_inbox_pending_waiting_label, kind, label)
                        : context.getString(R.string.utubot_inbox_pending_waiting, kind));
            }
        }

        return parts.isEmpty() ? null : String.join(LIST_DELIM, parts);
    }

    private static String pendingKind(Context context, @Nullable String kind) {
        if (InboxKind.CUT.equals(kind)) {
            return context.getString(R.string.utubot_inbox_one_cut);
        }
        if (InboxKind.CAPTIONS.equals(kind)) {
            return context.getString(R.string.utubot_captions);
        }
        if ("transcript".equals(kind)) {
            return context.getString(R.string.utubot_inbox_transcript);
        }
        return kind != null ? kind : context.getString(R.string.utubot_inbox_one_cut);
    }

    /**
     * When the newest result came in: "just now", "12 min ago", "3 h ago", "yesterday", "4 days ago"
     */
    public static String whenText(Context context, double createdAt, long nowMs) {
        long seconds = Math.max(0, Math.round(nowMs / 1000.0 - createdAt));

        if (seconds < SECONDS_PER_MINUTE) {
            return context.getString(R.string.utubot_inbox_when_now);
        }
        if (seconds < SECONDS_PER_HOUR) {
            return context.getString(R.string.utubot_inbox_when_minutes, seconds / SECONDS_PER_MINUTE);
        }
        if (seconds < SECONDS_PER_DAY) {
            return context.getString(R.string.utubot_inbox_when_hours, seconds / SECONDS_PER_HOUR);
        }
        if (seconds < 2 * SECONDS_PER_DAY) {
            return context.getString(R.string.utubot_inbox_when_yesterday);
        }
        return context.getString(R.string.utubot_inbox_when_days, seconds / SECONDS_PER_DAY);
    }

    /**
     * Whether the video sits in the quieter "also looked at" part (summary-only tiles, no deliberate ready result or deliberate
     * pending work): the part marker the server's answer carries on the tile's list, not inferred from its ready kinds
     */
    public static boolean isSummaryOnly(@Nullable Video video) {
        return video != null && video.inboxAlsoLookedAt;
    }

    /**
     * The first result of a grouped tile (deliberate results first, newest first within each): what opening or stepping to
     * the tile opens, null for an older flat tile or an empty one
     */
    @Nullable
    public static InboxItem primaryResult(@Nullable Video video) {
        InboxVideo tile = video != null ? video.inboxVideo : null;

        if (tile == null || tile.results == null) {
            return null;
        }

        for (InboxItem item : tile.results) {
            if (item != null) {
                return item;
            }
        }

        return null;
    }

    /**
     * The ids of all the video's results: dismissing the row hides them all
     */
    public static List<Long> resultIds(@Nullable Video video) {
        List<Long> ids = new ArrayList<>();
        InboxVideo tile = video != null ? video.inboxVideo : null;

        if (tile != null && tile.results != null) {
            for (InboxItem item : tile.results) {
                if (item != null && item.id > 0) {
                    ids.add(item.id);
                }
            }
        }

        if (ids.isEmpty() && video != null && video.inboxId > 0) {
            ids.add(video.inboxId);
        }

        return ids;
    }

    private static String primaryKind(InboxVideo tile) {
        if (tile != null && tile.results != null && !tile.results.isEmpty()) {
            InboxItem first = tile.results.get(0);
            return first != null ? first.kind : null;
        }
        return null;
    }

    private static long primaryId(InboxVideo tile) {
        if (tile != null && tile.results != null && !tile.results.isEmpty()) {
            InboxItem first = tile.results.get(0);
            return first != null ? first.id : 0;
        }
        return 0;
    }

    /**
     * What the result is, for the side panel's list: "Cut · Only the demo", "Summary · TL;DR", "Research · English",
     * "HQ captions · English (HQ)", with the length last when known: "Cut · Only the demo · 5:02"
     */
    public static String resultLabel(Context context, InboxItem item) {
        String kind;
        String detail;

        switch (item.kind) {
            case InboxKind.CUT:
                kind = context.getString(R.string.utubot_cut);
                detail = item.label != null && !item.label.trim().isEmpty() ? item.label.trim() : null;
                break;
            case InboxKind.SUMMARY:
                kind = context.getString(R.string.utubot_summary);
                detail = detailForSummary(context, item);
                break;
            case InboxKind.RESEARCH:
                kind = context.getString(R.string.utubot_research);
                detail = resultIdLabel(context, item.resultId);
                break;
            case InboxKind.CAPTIONS:
                kind = context.getString(R.string.utubot_captions);
                detail = resultIdLabel(context, item.resultId);
                break;
            default:
                return item.title != null ? item.title : item.videoId;
        }

        String label = detail != null ? kind + SECONDARY_DELIM + detail : kind;

        if (item.lengthS != UtubotModels.UNKNOWN && item.lengthS > 0) {
            label = label + SECONDARY_DELIM + formatLength(item.lengthS);
        }

        return label;
    }

    /**
     * The video's length as m:ss, or h:m:ss past an hour
     */
    private static String formatLength(int seconds) {
        long hours = TimeUnit.SECONDS.toHours(seconds);
        long minutes = TimeUnit.SECONDS.toMinutes(seconds) % 60;
        long secs = seconds % 60;

        return hours > 0
                ? String.format(Locale.ROOT, "%d:%02d:%02d", hours, minutes, secs)
                : String.format(Locale.ROOT, "%d:%02d", minutes, secs);
    }

    /**
     * A length in words for the ready line: "12 min", "1 h 2 min", "45 s"
     */
    private static String formatLengthWords(int seconds) {
        long hours = seconds / SECONDS_PER_HOUR;
        long minutes = seconds % SECONDS_PER_HOUR / SECONDS_PER_MINUTE;

        if (hours > 0) {
            return minutes > 0
                    ? String.format(Locale.ROOT, "%d h %d min", hours, minutes)
                    : String.format(Locale.ROOT, "%d h", hours);
        }
        if (minutes > 0) {
            return String.format(Locale.ROOT, "%d min", minutes);
        }
        return String.format(Locale.ROOT, "%d s", seconds);
    }

    private static String detailForSummary(Context context, InboxItem item) {
        if (item.label != null && !item.label.trim().isEmpty()) {
            return item.label.trim();
        }

        String key = item.promptKey != null && !item.promptKey.trim().isEmpty()
                ? item.promptKey.trim()
                : (item.resultId != null && !item.resultId.trim().isEmpty() ? item.resultId.trim() : null);

        return key;
    }

    /**
     * The language a research or caption result is in, from its result id; the fallback is the raw id
     */
    private static String resultIdLabel(Context context, String resultId) {
        if (resultId == null || resultId.trim().isEmpty()) {
            return null;
        }

        String code = resultId.trim();
        Locale locale = new Locale(code.contains("-") ? code.substring(0, code.indexOf('-')) : code);

        return locale.getDisplayName(Locale.ROOT);
    }
}
