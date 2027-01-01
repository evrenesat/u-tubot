package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;

import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.BrowseSection;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.VideoGroup;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.InboxItem;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.InboxPending;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.InboxVideo;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.InboxVideoList;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.InboxKind;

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
 * The Inbox section's grouped rows (UTB-3550): one dense row per video with all its results inside, deliberate videos first,
 * summary-only videos in the quieter "also looked at" part, ready and pending text, and the result labels of the side panel.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotInboxSectionTest {
    private final Context mContext = RuntimeEnvironment.getApplication();

    @Test
    public void fiveResultsOfOneVideoGiveOneRowWithFiveEntries() {
        InboxVideo tile = tile(VIDEO, 1763900000.0, true);
        tile.title = "A video";
        tile.channel = "A channel";
        tile.thumbnail = "https://i.ytimg.com/vi/dQw4w9WgXcQ/mqdefault.jpg";
        tile.lengthS = 754;
        tile.results = Arrays.asList(
                cut("cut1", "Only the interviews", 720),
                summary("s1", "TL;DR"),
                summary("s2", "Key takeaways"),
                summary("s3", "Worth watching?"),
                summary("s4", "Explain like I'm new"));

        Video video = UtubotInboxSection.toVideo(mContext, tile);

        assertEquals("dQw4w9WgXcQ", video.videoId);
        assertEquals("A video", video.title);
        assertEquals("A channel", video.author);
        assertEquals("https://i.ytimg.com/vi/dQw4w9WgXcQ/mqdefault.jpg", video.cardImageUrl);
        assertEquals("12:34", video.badge);
        assertEquals(InboxKind.CUT, video.inboxKind);
        assertEquals("Your cut: Only the interviews \u00b7 12 min, 4 summaries", video.secondTitle.toString());
        assertTrue(UtubotInboxSection.resultIds(video).size() == 5);
    }

    @Test
    public void theRowSaysWhatIsReadyInAFewWords() {
        InboxVideo cuts = tile("a", 1.0, false);
        cuts.results = Arrays.asList(cut("c1", null, -1), cut("c2", null, -1));
        assertEquals("2 cuts", UtubotInboxSection.readyText(mContext, cuts));

        InboxVideo research = tile("a", 1.0, false);
        research.results = Arrays.asList(research("en"), captions("de"));
        assertEquals("Research, HQ captions", UtubotInboxSection.readyText(mContext, research));

        InboxVideo summaries = tile("a", 1.0, false);
        summaries.results = Collections.singletonList(summary("s1", null));
        assertEquals("1 summary", UtubotInboxSection.readyText(mContext, summaries));
    }

    @Test
    public void whatIsStillBeingMadeShowsItsProgress() {
        InboxVideo tile = tile(VIDEO, 1.0, true);
        tile.results = Collections.singletonList(cut("c1", "Only the interviews", 720));
        InboxPending building = pending(InboxKind.CUT, "processing", 0.7f);
        building.label = "Only the interviews";
        InboxPending waiting = pending(InboxKind.CAPTIONS, "waiting", 0f);
        tile.pending = Arrays.asList(building, waiting);

        assertEquals("Cut building: Only the interviews \u00b7 70%, HQ captions waiting",
                UtubotInboxSection.pendingText(mContext, tile));
        assertEquals("Your cut: Only the interviews \u00b7 12 min \u00b7 Cut building: Only the interviews \u00b7 70%, HQ captions waiting",
                UtubotInboxSection.tileLine(mContext, tile));
    }

    @Test
    public void theWhenTextIsRelative() {
        long now = 1_000_000_000_000L;
        assertEquals("just now", UtubotInboxSection.whenText(mContext, now / 1000.0 - 10, now));
        assertEquals("12 min ago", UtubotInboxSection.whenText(mContext, now / 1000.0 - 720, now));
        assertEquals("3 h ago", UtubotInboxSection.whenText(mContext, now / 1000.0 - 3 * 3600, now));
        assertEquals("yesterday", UtubotInboxSection.whenText(mContext, now / 1000.0 - 86_400, now));
        assertEquals("4 days ago", UtubotInboxSection.whenText(mContext, now / 1000.0 - 4 * 86_400, now));
    }

    @Test
    public void deliberateVideosComeFirstAndSummaryOnlyVideosAreTheQuieterPart() {
        BrowseSection section = new BrowseSection(UtubotInboxSection.ID, mContext.getString(R.string.utubot_inbox_title),
                BrowseSection.TYPE_LIST, 0);
        InboxVideoList list = new InboxVideoList();
        InboxVideo deliberate = tile("vid1", 10.0, true);
        deliberate.results = Collections.singletonList(cut("c1", null, -1));
        InboxVideo summaryOnly = tile("vid2", 20.0, true);
        summaryOnly.results = Collections.singletonList(summary("s1", null));
        list.videos = Collections.singletonList(deliberate);
        list.alsoLookedAt = Collections.singletonList(summaryOnly);
        list.unread = 1;

        VideoGroup group = UtubotInboxSection.toGroup(mContext, section, list);

        assertEquals(UtubotInboxSection.ID, group.getSection().getId());
        assertEquals(2, group.getVideos().size());
        assertEquals("vid1", group.getVideos().get(0).videoId);
        assertEquals("vid2", group.getVideos().get(1).videoId);
        assertFalse(UtubotInboxSection.isSummaryOnly(group.getVideos().get(0)));
        assertTrue(UtubotInboxSection.isSummaryOnly(group.getVideos().get(1)));
        assertEquals(1, list.unreadCount());
    }

    @Test
    public void aDeliberateTileWithReadySummaryAndPendingCutIsNotTheQuieterPart() {
        BrowseSection section = new BrowseSection(UtubotInboxSection.ID, mContext.getString(R.string.utubot_inbox_title),
                BrowseSection.TYPE_LIST, 0);
        InboxVideoList list = new InboxVideoList();
        InboxVideo deliberate = tile("vid1", 10.0, true);
        deliberate.results = Collections.singletonList(summary("s1", null));
        deliberate.pending = Collections.singletonList(pending(InboxKind.CUT, "processing", 0.7f));
        InboxVideo quiet = tile("vid2", 20.0, true);
        quiet.results = Collections.singletonList(summary("s2", null));
        list.videos = Collections.singletonList(deliberate);
        list.alsoLookedAt = Collections.singletonList(quiet);
        list.unread = 0;

        VideoGroup group = UtubotInboxSection.toGroup(mContext, section, list);

        assertFalse("a deliberate summary tile with a pending user cut stays out of Also looked at",
                UtubotInboxSection.isSummaryOnly(group.getVideos().get(0)));
        assertTrue("the true quiet summary tile is in Also looked at",
                UtubotInboxSection.isSummaryOnly(group.getVideos().get(1)));
    }

    @Test
    public void resultIdsAreAllTheResultsOfTheRow() {
        Video video = new Video();
        InboxVideo tile = tile(VIDEO, 1.0, true);
        tile.results = Arrays.asList(item(1, InboxKind.CUT, "c1"), item(2, InboxKind.SUMMARY, "s1"));
        video.inboxVideo = tile;
        video.inboxId = 9;

        assertEquals(Arrays.asList(1L, 2L), UtubotInboxSection.resultIds(video));

        Video legacy = new Video();
        legacy.inboxId = 9;
        assertEquals(Collections.singletonList(9L), UtubotInboxSection.resultIds(legacy));
    }

    @Test
    public void resultLabelForTheSidePanelKeepsTheResultWordsAndLength() {
        InboxItem cut = item(1, InboxKind.CUT, "cut1");
        cut.label = "Only the demo";
        cut.lengthS = 302;
        assertEquals("Director's cut \u00b7 Only the demo \u00b7 5:02", UtubotInboxSection.resultLabel(mContext, cut));

        assertEquals("Research \u00b7 English", UtubotInboxSection.resultLabel(mContext, item(2, InboxKind.RESEARCH, "en")));
        assertEquals("HQ captions \u00b7 German", UtubotInboxSection.resultLabel(mContext, item(3, InboxKind.CAPTIONS, "de")));
        InboxItem summary = item(4, InboxKind.SUMMARY, "keep-the-demo");
        assertEquals("Summary \u00b7 keep-the-demo", UtubotInboxSection.resultLabel(mContext, summary));
    }

    @Test
    public void onlyTheInboxRowsAreInboxCards() {
        BrowseSection inbox = new BrowseSection(UtubotInboxSection.ID, "Inbox", BrowseSection.TYPE_LIST, 0);
        VideoGroup group = UtubotInboxSection.toGroup(mContext, inbox, inboxList());

        assertTrue(UtubotInboxOpen.isInbox(group.getVideos().get(0)));
        assertFalse(UtubotInboxOpen.isInbox(new Video()));
        assertFalse(UtubotInboxOpen.isInbox(null));
    }

    @Test
    public void aTitleFallsBackToTheVideoId() {
        InboxVideo tile = tile(VIDEO, 1.0, false);
        tile.title = null;
        tile.results = Collections.singletonList(summary("s1", null));

        assertEquals(VIDEO, UtubotInboxSection.toVideo(mContext, tile).title);
    }

    private InboxVideoList inboxList() {
        InboxVideoList list = new InboxVideoList();
        InboxVideo tile = tile(VIDEO, 1.0, true);
        tile.results = Collections.singletonList(cut("cut1", null, -1));
        list.videos = Collections.singletonList(tile);
        return list;
    }

    private static final String VIDEO = "dQw4w9WgXcQ";

    private static InboxVideo tile(String videoId, double createdAt, boolean unread) {
        InboxVideo tile = new InboxVideo();
        tile.videoId = videoId;
        tile.createdAt = createdAt;
        tile.unread = unread;
        return tile;
    }

    private static InboxItem item(long id, String kind, String resultId) {
        InboxItem item = new InboxItem();
        item.id = id;
        item.kind = kind;
        item.videoId = VIDEO;
        item.resultId = resultId;
        return item;
    }

    private static InboxItem cut(String resultId, String label, int lengthS) {
        InboxItem item = item(1, InboxKind.CUT, resultId);
        item.label = label;
        item.lengthS = lengthS;
        return item;
    }

    private static InboxItem summary(String resultId, String label) {
        InboxItem item = item(2, InboxKind.SUMMARY, resultId);
        item.label = label;
        return item;
    }

    private static InboxItem research(String resultId) {
        return item(3, InboxKind.RESEARCH, resultId);
    }

    private static InboxItem captions(String resultId) {
        return item(4, InboxKind.CAPTIONS, resultId);
    }

    private static InboxPending pending(String kind, String state, float progress) {
        InboxPending pending = new InboxPending();
        pending.kind = kind;
        pending.state = state;
        pending.progress = progress;
        return pending;
    }
}
