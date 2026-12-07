package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;

import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.BrowseSection;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.VideoGroup;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.CutState;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.InboxItem;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.InboxKind;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.InboxList;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.JobState;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.ProcessedCaption;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.ProcessedCut;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.ProcessedItem;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.ProcessedList;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.ResultsFeed;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.ShelfGroup;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.ShelfList;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.ShelfState;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.ShelfVideo;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

/**
 * The merged Results section (UTB-1083): Inbox, Later and Processed become one section. This first pins what each of the three
 * sections shows today (one tile per result for the Inbox, the state line for Later, the processed line for Processed), then the
 * merged feed: one tile per video, newest first, with every result of the video listed inside, unread marked, and the filters
 * All, Unread, Later, Cuts, Captions and Research.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotResultsSectionTest {
    private final Context mContext = RuntimeEnvironment.getApplication();

    // ------------------------------------------------- today's content, pinned before the merge

    /** The Inbox section today: one tile per ready result, newest first, with what the result is under the title (PR 420, 410) */
    @Test
    public void theInboxTodayIsOneTilePerResultNewestFirst() {
        InboxList inbox = inboxList(
                item(4, InboxKind.CAPTIONS, "shared", "de", 1763901000.0, false),
                item(3, InboxKind.CUT, "shared", "cut1", 1763900500.0, false),
                item(2, InboxKind.SUMMARY, "other", "kw-keep", 1763900000.0, true));

        VideoGroup group = UtubotInboxSection.toGroup(mContext, inboxSection(), inbox);

        assertEquals(3, group.getVideos().size());
        assertEquals(InboxKind.CAPTIONS, group.getVideos().get(0).inboxKind);
        assertEquals("HQ captions · German", group.getVideos().get(0).secondTitle.toString());
        assertEquals(4L, group.getVideos().get(0).inboxId);
        assertEquals("Director's cut · Only the demo", group.getVideos().get(1).secondTitle.toString());
        assertEquals(3L, group.getVideos().get(1).inboxId);
        assertEquals("Summary · kw-keep", group.getVideos().get(2).secondTitle.toString());
    }

    /** The Later section today: the shelf of videos in slow processing, waiting first then processing then ready (PR 416) */
    @Test
    public void theLaterTodayIsTheShelfOfSlowProcessing() {
        ShelfList shelf = shelfList(
                shelfGroup(ShelfState.WAITING, shelfVideo("waiting-1", ShelfState.WAITING, 0)),
                shelfGroup(ShelfState.PROCESSING, shelfVideo("processing-1", ShelfState.PROCESSING, 0.4)),
                shelfGroup(ShelfState.READY, shelfVideo("ready-1", ShelfState.READY, 0)));

        VideoGroup group = UtubotLaterSection.toGroup(mContext, laterSection(), shelf);

        assertEquals(3, group.getVideos().size());
        assertEquals("Waiting", group.getVideos().get(0).secondTitle.toString());
        assertEquals(ShelfState.WAITING, group.getVideos().get(0).shelfState);
        assertEquals("Processing · 40%", group.getVideos().get(1).secondTitle.toString());
        assertEquals("ready-1", group.getVideos().get(2).videoId);
    }

    /** The Processed section today: one tile per processed video, newest last change first, with length and what was done (UTB-168) */
    @Test
    public void theProcessedTodayIsOneTilePerVideoWithWhatWasDone() {
        ProcessedItem video = processedItem("processed-1", "Processed video");
        video.durationSec = 633;
        video.summary = true;
        video.captions = Collections.singletonList(caption(JobState.READY));
        video.cuts = Collections.singletonList(cut(CutState.READY, "Only the demo"));

        VideoGroup group = UtubotProcessedSection.toGroup(mContext, processedSection(), processedList(video));

        assertEquals(1, group.getVideos().size());
        Video tile = group.getVideos().get(0);
        assertEquals("processed-1", tile.videoId);
        assertEquals("10:33", tile.badge);
        assertEquals("HQ captions: ready • Cut ready: Only the demo • Summary ready", tile.secondTitle.toString());
    }

    // ------------------------------------------------- the merged feed

    /** One tile per video, newest first, with every result of the video listed inside */
    @Test
    public void theMergedFeedHasOneTilePerVideoNewestFirst() {
        ResultsFeed feed = feed(
                inboxList(
                        item(4, InboxKind.CAPTIONS, "shared", "de", 1763901000.0, false),
                        item(3, InboxKind.CUT, "shared", "cut1", 1763900500.0, false),
                        item(2, InboxKind.SUMMARY, "other", "kw-keep", 1763900000.0, true)),
                shelfList(
                        shelfGroup(ShelfState.WAITING, shelfVideo("waiting-1", ShelfState.WAITING, 0)),
                        shelfGroup(ShelfState.READY, shelfVideo("ready-1", ShelfState.READY, 0))),
                processedList(processedItem("processed-1", "Processed video")));

        VideoGroup group = UtubotResultsSection.toGroup(mContext, section(), feed, UtubotResultsSection.FILTER_ALL);

        assertEquals(5, group.getVideos().size());
        assertEquals("shared", group.getVideos().get(0).videoId);
        assertEquals("HQ captions · German • Director's cut · Only the demo • 2 unread",
                group.getVideos().get(0).secondTitle.toString());
        assertEquals("other", group.getVideos().get(1).videoId);
        assertEquals("Summary · kw-keep", group.getVideos().get(1).secondTitle.toString());
        assertEquals("waiting-1", group.getVideos().get(2).videoId);
        assertEquals("Waiting", group.getVideos().get(2).secondTitle.toString());
        assertEquals("ready-1", group.getVideos().get(3).videoId);
        assertEquals("Ready", group.getVideos().get(3).secondTitle.toString());
        assertEquals("processed-1", group.getVideos().get(4).videoId);
    }

    /** A video in two sources is one tile: its inbox results first, then the shelf's state, then the processed line */
    @Test
    public void aVideoInTheInboxAndTheProcessedFeedIsOneTile() {
        ProcessedItem processed = processedItem("shared", "Shared video");
        processed.captions = Collections.singletonList(caption(JobState.READY));

        ResultsFeed feed = feed(
                inboxList(item(1, InboxKind.CUT, "shared", "cut1", 1763900500.0, false)),
                shelfList(),
                processedList(processed));

        VideoGroup group = UtubotResultsSection.toGroup(mContext, section(), feed, UtubotResultsSection.FILTER_ALL);

        assertEquals(1, group.getVideos().size());
        Video tile = group.getVideos().get(0);
        assertEquals("shared", tile.videoId);
        assertEquals("Director's cut · Only the demo • HQ captions: ready • 1 unread", tile.secondTitle.toString());
    }

    /** An unread result marks its tile: the count is the tile's, under the title */
    @Test
    public void anUnreadResultMarksItsTile() {
        ResultsFeed feed = feed(
                inboxList(item(4, InboxKind.CAPTIONS, "shared", "de", 1763901000.0, false)),
                shelfList(),
                processedList());

        VideoGroup group = UtubotResultsSection.toGroup(mContext, section(), feed, UtubotResultsSection.FILTER_ALL);

        Video tile = group.getVideos().get(0);
        assertTrue(UtubotResultsSection.isUnread(tile));
        assertEquals("HQ captions · German • 1 unread", tile.secondTitle.toString());

        // Read: no mark
        ResultsFeed read = feed(
                inboxList(item(4, InboxKind.CAPTIONS, "shared", "de", 1763901000.0, true)),
                shelfList(),
                processedList());
        VideoGroup readGroup = UtubotResultsSection.toGroup(mContext, section(), read, UtubotResultsSection.FILTER_ALL);
        assertFalse(UtubotResultsSection.isUnread(readGroup.getVideos().get(0)));
        assertEquals("HQ captions · German", readGroup.getVideos().get(0).secondTitle.toString());
    }

    /** The unread count of the feed, for the rail's badge */
    @Test
    public void theFeedCountsTheUnreadResults() {
        ResultsFeed feed = feed(
                inboxList(
                        item(4, InboxKind.CAPTIONS, "shared", "de", 1763901000.0, false),
                        item(3, InboxKind.CUT, "shared", "cut1", 1763900500.0, false),
                        item(2, InboxKind.SUMMARY, "other", "kw-keep", 1763900000.0, true)),
                shelfList(),
                processedList());

        assertEquals(2, feed.unreadCount());
    }

    // ------------------------------------------------- the filters

    /** Unread: only the tiles with a result the viewer hasn't read */
    @Test
    public void theUnreadFilterKeepsOnlyTheUnreadTiles() {
        ResultsFeed feed = feed(
                inboxList(
                        item(4, InboxKind.CAPTIONS, "unread-video", "de", 1763901000.0, false),
                        item(2, InboxKind.SUMMARY, "read-video", "kw-keep", 1763900000.0, true)),
                shelfList(),
                processedList());

        VideoGroup group = UtubotResultsSection.toGroup(mContext, section(), feed, UtubotResultsSection.FILTER_UNREAD);

        assertEquals(1, group.getVideos().size());
        assertEquals("unread-video", group.getVideos().get(0).videoId);
    }

    /** Later: only the videos in the slow pipeline */
    @Test
    public void theLaterFilterKeepsOnlyTheShelfVideos() {
        ResultsFeed feed = feed(
                inboxList(item(1, InboxKind.CUT, "inbox-only", "cut1", 1763900500.0, false)),
                shelfList(shelfGroup(ShelfState.WAITING, shelfVideo("shelf-video", ShelfState.WAITING, 0))),
                processedList(processedItem("processed-only", "Processed video")));

        VideoGroup group = UtubotResultsSection.toGroup(mContext, section(), feed, UtubotResultsSection.FILTER_LATER);

        assertEquals(1, group.getVideos().size());
        assertEquals("shelf-video", group.getVideos().get(0).videoId);
    }

    /** Cuts: the videos with a cut result (an inbox cut, a ready shelf cut or a cut request in the processed feed) */
    @Test
    public void theCutsFilterKeepsTheVideosWithACut() {
        ProcessedItem processed = processedItem("processed-cuts", "Processed video");
        processed.cuts = Collections.singletonList(cut(CutState.READY, "Only the demo"));

        ResultsFeed feed = feed(
                inboxList(
                        item(1, InboxKind.CUT, "inbox-cut", "cut1", 1763900500.0, false),
                        item(2, InboxKind.SUMMARY, "no-cut", "kw-keep", 1763900000.0, false)),
                shelfList(shelfGroup(ShelfState.READY, shelfVideo("shelf-cut", ShelfState.READY, 0, true))),
                processedList(processed));

        VideoGroup group = UtubotResultsSection.toGroup(mContext, section(), feed, UtubotResultsSection.FILTER_CUTS);

        assertEquals(3, group.getVideos().size());
        assertEquals("inbox-cut", group.getVideos().get(0).videoId);
        assertEquals("shelf-cut", group.getVideos().get(1).videoId);
        assertEquals("processed-cuts", group.getVideos().get(2).videoId);
    }

    /** Captions: the videos with a caption result */
    @Test
    public void theCaptionsFilterKeepsTheVideosWithCaptions() {
        ResultsFeed feed = feed(
                inboxList(
                        item(4, InboxKind.CAPTIONS, "inbox-captions", "de", 1763901000.0, false),
                        item(1, InboxKind.CUT, "no-captions", "cut1", 1763900500.0, false)),
                shelfList(),
                processedList());

        VideoGroup group = UtubotResultsSection.toGroup(mContext, section(), feed, UtubotResultsSection.FILTER_CAPTIONS);

        assertEquals(1, group.getVideos().size());
        assertEquals("inbox-captions", group.getVideos().get(0).videoId);
    }

    /** Research: the videos with a research answer */
    @Test
    public void theResearchFilterKeepsTheVideosWithResearch() {
        ResultsFeed feed = feed(
                inboxList(
                        item(5, InboxKind.RESEARCH, "research-video", "en", 1763901000.0, false),
                        item(1, InboxKind.CUT, "no-research", "cut1", 1763900500.0, false)),
                shelfList(),
                processedList());

        VideoGroup group = UtubotResultsSection.toGroup(mContext, section(), feed, UtubotResultsSection.FILTER_RESEARCH);

        assertEquals(1, group.getVideos().size());
        assertEquals("research-video", group.getVideos().get(0).videoId);
    }

    /** An empty feed: the section says it in its own words */
    @Test
    public void anEmptyFeedHasNoTile() {
        VideoGroup group = UtubotResultsSection.toGroup(mContext, section(), feed(inboxList(), shelfList(), processedList()),
                UtubotResultsSection.FILTER_ALL);

        assertTrue(group.isEmpty());
        assertEquals(mContext.getString(R.string.utubot_results_title), group.getTitle());
    }

    /** A filter that matches nothing says so in its own words */
    @Test
    public void aFilterWithoutMatchesSaysSo() {
        ResultsFeed feed = feed(
                inboxList(item(1, InboxKind.CUT, "only-cuts", "cut1", 1763900500.0, false)),
                shelfList(),
                processedList());

        VideoGroup group = UtubotResultsSection.toGroup(mContext, section(), feed, UtubotResultsSection.FILTER_RESEARCH);

        assertTrue(group.isEmpty());
    }

    // ------------------------------------------------- the section's own wiring

    /** The section carries the Results name and the merged section's id */
    @Test
    public void theSectionCarriesTheResultsTitleAndId() {
        BrowseSection section = section();
        ResultsFeed feed = feed(inboxList(item(1, InboxKind.CUT, "a", "cut1", 1763900500.0, false)), shelfList(), processedList());

        VideoGroup group = UtubotResultsSection.toGroup(mContext, section, feed, UtubotResultsSection.FILTER_ALL);

        assertEquals(UtubotResultsSection.ID, section.getId());
        assertEquals(mContext.getString(R.string.utubot_results_title), group.getTitle());
        assertEquals(VideoGroup.ACTION_REPLACE, group.getAction());
    }

    /** The merged tiles are results tiles: opening one opens its newest unread result where it stands */
    @Test
    public void onlyTheResultsTilesAreResultCards() {
        ResultsFeed feed = feed(inboxList(item(1, InboxKind.CUT, "a", "cut1", 1763900500.0, false)), shelfList(), processedList());
        VideoGroup group = UtubotResultsSection.toGroup(mContext, section(), feed, UtubotResultsSection.FILTER_ALL);

        assertTrue(UtubotResultsOpen.isResult(group.getVideos().get(0)));
        assertFalse(UtubotResultsOpen.isResult(new Video()));
        assertFalse(UtubotResultsOpen.isResult(null));
    }

    /** The filter row: the six filters in the owner's order, with their labels */
    @Test
    public void theFilterRowHasTheSixFilters() {
        List<String> filters = UtubotResultsSection.filters(mContext);

        assertEquals(Arrays.asList("All", "Unread", "Later", "Cuts", "Captions", "Research"), filters);
    }

    // ------------------------------------------------- fixtures

    private BrowseSection section() {
        return new BrowseSection(UtubotResultsSection.ID, mContext.getString(R.string.utubot_results_title), BrowseSection.TYPE_GRID, 0);
    }

    private BrowseSection inboxSection() {
        return new BrowseSection(UtubotInboxSection.ID, mContext.getString(R.string.utubot_inbox_title), BrowseSection.TYPE_GRID, 0);
    }

    private BrowseSection laterSection() {
        return new BrowseSection(UtubotLaterSection.ID, mContext.getString(R.string.utubot_later_title), BrowseSection.TYPE_GRID, 0);
    }

    private BrowseSection processedSection() {
        return new BrowseSection(UtubotProcessedSection.ID, mContext.getString(R.string.utubot_processed_title), BrowseSection.TYPE_GRID, 0);
    }

    private ResultsFeed feed(InboxList inbox, ShelfList shelf, ProcessedList processed) {
        ResultsFeed feed = new ResultsFeed();
        feed.inbox = inbox;
        feed.shelf = shelf;
        feed.processed = processed;
        return feed;
    }

    private static InboxList inboxList(InboxItem... items) {
        InboxList list = new InboxList();
        list.items = new ArrayList<>(Arrays.asList(items));
        list.unread = 0;

        for (InboxItem item : items) {
            if (!item.isRead()) {
                list.unread++;
            }
        }

        return list;
    }

    private static InboxItem item(long id, String kind, String videoId, String resultId, double createdAt, boolean read) {
        InboxItem item = new InboxItem();
        item.id = id;
        item.kind = kind;
        item.videoId = videoId;
        item.resultId = resultId;
        item.title = "A video";
        item.createdAt = createdAt;
        item.read = read;

        if (InboxKind.CUT.equals(kind)) {
            item.label = "Only the demo";
        } else if (InboxKind.SUMMARY.equals(kind)) {
            item.promptKey = resultId;
        }

        return item;
    }

    private static ShelfList shelfList(ShelfGroup... groups) {
        ShelfList list = new ShelfList();
        list.groups = new ArrayList<>(Arrays.asList(groups));
        return list;
    }

    private static ShelfGroup shelfGroup(String state, ShelfVideo... videos) {
        ShelfGroup group = new ShelfGroup();
        group.state = state;
        group.videos = new ArrayList<>(Arrays.asList(videos));
        return group;
    }

    private static ShelfVideo shelfVideo(String videoId, String state, double progress) {
        return shelfVideo(videoId, state, progress, false);
    }

    private static ShelfVideo shelfVideo(String videoId, String state, double progress, boolean cuts) {
        ShelfVideo video = new ShelfVideo();
        video.videoId = videoId;
        video.state = state;
        video.progress = progress;
        video.cuts = cuts;
        return video;
    }

    private static ProcessedList processedList(ProcessedItem... items) {
        ProcessedList list = new ProcessedList();
        list.videos = new ArrayList<>(Arrays.asList(items));
        return list;
    }

    private static ProcessedItem processedItem(String videoId, String title) {
        ProcessedItem item = new ProcessedItem();
        item.videoId = videoId;
        item.title = title;
        return item;
    }

    private static ProcessedCaption caption(String state) {
        ProcessedCaption caption = new ProcessedCaption();
        caption.jobId = "job";
        caption.state = state;
        return caption;
    }

    private static ProcessedCut cut(String state, String presetLabel) {
        ProcessedCut cut = new ProcessedCut();
        cut.requestId = "request";
        cut.state = state;
        cut.presetLabel = presetLabel;
        return cut;
    }
}