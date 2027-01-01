package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.app.Activity;

import com.liskovsoft.mediaserviceinterfaces.data.MediaGroup;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.BrowseSection;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.VideoGroup;
import com.liskovsoft.smartyoutubetv2.common.prefs.HomeRowsData;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.InboxItem;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.InboxPending;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.InboxVideo;

import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import java.io.File;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotBrowseCacheTest {
    private static final long MINUTE = 60_000;
    private static final String IDENTITY = "en_US|owner";
    private Activity mActivity;
    private File mRoot;

    @Before
    public void setUp() {
        mActivity = Robolectric.buildActivity(Activity.class).setup().get();
        mRoot = new File(mActivity.getFilesDir(), "utubot_browse_test");
        clear(mRoot);
    }

    @After
    public void tearDown() {
        clear(mRoot);
    }

    @Test
    public void contentShowsImmediatelyAndRefreshesOnlyAfterTheNamedMinutes() {
        UtubotBrowseCache cache = new UtubotBrowseCache(mRoot);
        BrowseSection section = section();
        long loadedAt = 1_000_000;

        cache.save(section, Collections.singletonList(group(section, "Home", -1, "aaa")), IDENTITY, loadedAt);

        assertEquals(UtubotBrowseCache.State.FRESH, cache.state(section.getId(), section.getType(), IDENTITY, loadedAt + 5 * MINUTE - 1, 5));
        assertEquals(UtubotBrowseCache.State.STALE, cache.state(section.getId(), section.getType(), IDENTITY, loadedAt + 5 * MINUTE, 5));

        List<VideoGroup> groups = cache.groups(section, IDENTITY);

        assertNotNull(groups);
        assertEquals(1, groups.size());
        assertEquals("Home", groups.get(0).getTitle());
        assertEquals("aaa", groups.get(0).getVideos().get(0).videoId);
    }

    @Test
    public void theDiskCacheSurvivesAnAppRestart() {
        UtubotBrowseCache first = new UtubotBrowseCache(mRoot);
        BrowseSection section = section();

        first.save(section, Collections.singletonList(group(section, "Home", -1, "aaa", "bbb")), IDENTITY, 1_000_000);

        UtubotBrowseCache restarted = new UtubotBrowseCache(mRoot);
        List<VideoGroup> groups = restarted.groups(section, IDENTITY);

        assertNotNull(groups);
        assertEquals(2, groups.get(0).getVideos().size());
        assertEquals("Video aaa", groups.get(0).getVideos().get(0).title);
        assertEquals("Video bbb", groups.get(0).getVideos().get(1).title);
    }

    @Test
    public void aProcessedFilmTileKeepsItsReleaseFactsOnDisk() {
        BrowseSection section = section();
        VideoGroup group = group(section, "Processed", -1, "f9a57ca0f40");
        group.getVideos().get(0).releaseFacts = UtubotFilmReleases.Facts.fromBackend("f9a57ca0f40", "tt0338013", "movie", "tt0338013", "Eternal Sunshine",
                null, 0, 0, "Eternal.Sunshine.mkv", 74_200L);

        new UtubotBrowseCache(mRoot).save(section, Collections.singletonList(group), IDENTITY, 1_000_000);

        Video replayed = new UtubotBrowseCache(mRoot).groups(section, IDENTITY).get(0).getVideos().get(0);

        assertNotNull(replayed.releaseFacts);
        assertEquals("Eternal.Sunshine.mkv|74200", replayed.releaseFacts.releaseKey());
        assertEquals("tt0338013", replayed.releaseFacts.progressId);
    }

    @Test
    public void aGroupedInboxTileKeepsItsResultsPendingWorkAndKindOnDisk() {
        BrowseSection section = section(BrowseSection.TYPE_LIST, "Inbox");
        Video video = new Video();
        video.videoId = "aaa";
        video.title = "A video";
        video.author = "A channel";
        video.badge = "12:00";
        video.secondTitle = "Your cut: Only the demo · 12 min, 2 summaries · Cut building · 70%";
        InboxVideo tile = new InboxVideo();
        tile.videoId = "aaa";
        tile.title = "A video";
        tile.channel = "A channel";
        tile.thumbnail = "https://example.invalid/aaa.jpg";
        tile.lengthS = 720;
        tile.createdAt = 1_000_000;
        tile.unread = true;
        InboxItem cut = new InboxItem();
        cut.id = 3;
        cut.videoId = "aaa";
        cut.kind = "cut";
        cut.resultId = "cut1";
        cut.label = "Only the demo";
        cut.createdAt = 1_000_000;
        InboxItem summary = new InboxItem();
        summary.id = 4;
        summary.videoId = "aaa";
        summary.kind = "summary";
        summary.resultId = "builtin/tldr";
        summary.promptKey = "builtin/tldr";
        summary.label = "TL;DR";
        summary.read = true;
        summary.createdAt = 999_000;
        tile.results = java.util.Arrays.asList(cut, summary);
        InboxPending pending = new InboxPending();
        pending.kind = "cut";
        pending.state = "processing";
        pending.progress = 0.7f;
        pending.label = "Only the demo";
        pending.mode = "quick";
        pending.updatedAt = 999_500;
        tile.pending = Collections.singletonList(pending);
        video.inboxVideo = tile;
        video.inboxAlsoLookedAt = true;
        video.inboxKind = "cut";
        video.inboxId = 3;
        VideoGroup group = VideoGroup.from(Collections.singletonList(video), section, -1);

        new UtubotBrowseCache(mRoot).save(section, Collections.singletonList(group), IDENTITY, 1_000_000);

        Video replayed = new UtubotBrowseCache(mRoot).groups(section, IDENTITY).get(0).getVideos().get(0);

        assertEquals("cut", replayed.inboxKind);
        assertTrue(replayed.inboxAlsoLookedAt);
        assertEquals(3, replayed.inboxId);
        assertNotNull(replayed.inboxVideo);
        assertEquals("aaa", replayed.inboxVideo.videoId);
        assertEquals("A channel", replayed.inboxVideo.channel);
        assertEquals(720, replayed.inboxVideo.lengthS);
        assertTrue(replayed.inboxVideo.unread);
        assertEquals(2, replayed.inboxVideo.results.size());
        assertEquals("cut", replayed.inboxVideo.results.get(0).kind);
        assertEquals("cut1", replayed.inboxVideo.results.get(0).resultId);
        assertEquals("builtin/tldr", replayed.inboxVideo.results.get(1).promptKey);
        assertTrue(replayed.inboxVideo.results.get(1).read);
        assertEquals(1, replayed.inboxVideo.pending.size());
        assertEquals("processing", replayed.inboxVideo.pending.get(0).state);
        assertEquals(0.7f, replayed.inboxVideo.pending.get(0).progress, 0.001);
        assertEquals("quick", replayed.inboxVideo.pending.get(0).mode);
    }

    @Test
    public void aLayoutChangeDoesNotReplayTheOldGroups() {
        UtubotBrowseCache cache = new UtubotBrowseCache(mRoot);
        BrowseSection rows = section(BrowseSection.TYPE_ROW, "Playlists");
        BrowseSection grid = section(BrowseSection.TYPE_GRID, "Playlists");
        long loadedAt = 1_000_000;

        cache.save(rows, Collections.singletonList(group(rows, "Playlists", 0, "aaa")), IDENTITY, loadedAt);

        assertNull(cache.groups(grid, IDENTITY));
        assertEquals(UtubotBrowseCache.State.MISSING, cache.state(grid.getId(), grid.getType(), IDENTITY, loadedAt + 1, 5));
        assertFalse(new File(mRoot, grid.getId() + ".json").exists());
        // The entry made for the rows layout is gone: it can't be replayed after switching back either
        assertNull(cache.groups(rows, IDENTITY));
    }

    @Test
    public void aDiskEntryOfAnotherLayoutIsNotReadAfterARestart() {
        BrowseSection rows = section(BrowseSection.TYPE_ROW, "Playlists");
        BrowseSection grid = section(BrowseSection.TYPE_GRID, "Playlists");

        new UtubotBrowseCache(mRoot).save(rows, Collections.singletonList(group(rows, "Playlists", 0, "aaa")), IDENTITY, 1_000_000);

        UtubotBrowseCache restarted = new UtubotBrowseCache(mRoot);

        assertNull(restarted.groups(grid, IDENTITY));
        assertEquals(UtubotBrowseCache.State.MISSING, restarted.state(grid.getId(), grid.getType(), IDENTITY, 1_000_001, 5));
        assertNull(restarted.groups(rows, IDENTITY));
    }

    @Test
    public void anotherLocaleOrAccountDoesNotReadTheCache() {
        UtubotBrowseCache cache = new UtubotBrowseCache(mRoot);
        BrowseSection section = section();

        cache.save(section, Collections.singletonList(group(section, "Home", -1, "aaa")), IDENTITY, 1_000_000);

        assertNull(cache.groups(section, "tr_TR|owner"));
        assertNull(cache.groups(section, "en_US|partner"));
        assertEquals(UtubotBrowseCache.State.MISSING, cache.state(section.getId(), section.getType(), "tr_TR|owner", 1_000_000, 5));
        assertNotNull(cache.groups(section, IDENTITY));
    }

    @Test
    public void invalidationDropsTheMemoryAndTheDisk() {
        UtubotBrowseCache cache = new UtubotBrowseCache(mRoot);
        BrowseSection section = section();
        File[] files;

        cache.save(section, Collections.singletonList(group(section, "Home", -1, "aaa")), IDENTITY, 1_000_000);

        files = mRoot.listFiles();
        assertNotNull(files);
        assertEquals(1, files.length);

        cache.invalidate();

        assertNull(cache.groups(section, IDENTITY));
        files = mRoot.listFiles();
        assertNotNull(files);
        assertEquals(0, files.length);
    }

    @Test
    public void aRefreshAttemptCountsAsTheLastLoad() {
        UtubotBrowseCache cache = new UtubotBrowseCache(mRoot);
        BrowseSection section = section();
        long loadedAt = 1_000_000;

        cache.save(section, Collections.singletonList(group(section, "Home", -1, "aaa")), IDENTITY, loadedAt);
        cache.markAttempt(section.getId(), loadedAt + 4 * MINUTE);

        assertEquals(UtubotBrowseCache.State.FRESH, cache.state(section.getId(), section.getType(), IDENTITY, loadedAt + 4 * MINUTE + 1, 5));
        assertEquals(UtubotBrowseCache.State.STALE, cache.state(section.getId(), section.getType(), IDENTITY, loadedAt + 9 * MINUTE, 5));
    }

    @Test
    public void theRowFieldsTheCardsNeedAreKept() {
        UtubotBrowseCache cache = new UtubotBrowseCache(mRoot);
        BrowseSection section = section();
        Video video = new Video();
        video.videoId = "aaa";
        video.title = "A title";
        video.secondTitle = "A channel • 3 days ago";
        video.author = "A channel";
        video.cardImageUrl = "https://example.invalid/aaa.jpg";
        video.altCardImageUrl = "https://example.invalid/aaa-alt.jpg";
        video.badge = "12:34";
        video.percentWatched = 42;
        video.isShorts = true;
        video.isLive = true;
        video.channelId = "UCaaa";
        video.utubotMark = "Clickbait";
        video.itemType = 1;
        VideoGroup group = VideoGroup.from(Collections.singletonList(video), section, -1);
        group.setId(123);
        group.setTitle("Home");

        cache.save(section, Collections.singletonList(group), IDENTITY, 1_000_000);

        VideoGroup restored = cache.groups(section, IDENTITY).get(0);
        Video restoredVideo = restored.getVideos().get(0);

        assertEquals(123, restored.getId());
        assertEquals("Home", restored.getTitle());
        assertEquals("A title", restoredVideo.title);
        assertEquals("A channel • 3 days ago", restoredVideo.secondTitle);
        assertEquals("A channel", restoredVideo.author);
        assertEquals("https://example.invalid/aaa.jpg", restoredVideo.cardImageUrl);
        assertEquals("https://example.invalid/aaa-alt.jpg", restoredVideo.altCardImageUrl);
        assertEquals("12:34", restoredVideo.badge);
        assertEquals(42, restoredVideo.percentWatched, 0.001);
        assertTrue(restoredVideo.isShorts);
        assertTrue(restoredVideo.isLive);
        assertEquals("UCaaa", restoredVideo.channelId);
        assertEquals("Clickbait", restoredVideo.utubotMark);
        assertEquals(1, restoredVideo.itemType);
    }

    @Test
    public void aNextPageKeepsTheRowAndAddsItsVideos() {
        UtubotBrowseCache cache = new UtubotBrowseCache(mRoot);
        BrowseSection section = section();
        VideoGroup first = group(section, "Home", -1, "aaa");
        long loadedAt = 1_000_000;

        cache.save(section, Collections.singletonList(first), IDENTITY, loadedAt);

        Video aaa = first.getVideos().get(0);
        Video bbb = video("bbb");
        List<Video> videos = new ArrayList<>(first.getVideos());
        videos.add(bbb);
        VideoGroup page = VideoGroup.from(videos, section, -1);
        page.setId(first.getId());
        page.setTitle(first.getTitle());

        cache.append(section, page, IDENTITY, loadedAt + MINUTE);

        List<VideoGroup> groups = cache.groups(section, IDENTITY);

        assertEquals(1, groups.size());
        assertEquals(2, groups.get(0).getVideos().size());
        assertEquals("aaa", groups.get(0).getVideos().get(0).videoId);
        assertEquals("bbb", groups.get(0).getVideos().get(1).videoId);
        assertEquals(UtubotBrowseCache.State.FRESH, cache.state(section.getId(), section.getType(), IDENTITY, loadedAt + MINUTE + 1, 5));
        assertEquals("aaa", aaa.videoId);
    }

    @Test
    public void anOldRowIsFoundByItsTitleAndPosition() {
        BrowseSection section = section();
        VideoGroup oldFirst = group(section, "Home", 0, "aaa");
        VideoGroup oldSecond = group(section, "Subscriptions", 1, "bbb");
        List<VideoGroup> oldGroups = new ArrayList<>();

        oldGroups.add(oldFirst);
        oldGroups.add(oldSecond);

        assertEquals(oldSecond.getId(), UtubotBrowseCache.findOldId(oldGroups, group(section, "Subscriptions", 1, "ccc")));
        assertEquals(-1, UtubotBrowseCache.findOldId(oldGroups, group(section, "Watch later", 2, "ccc")));
    }

    @Test
    public void rowsSharingATitleTakeDifferentOldIds() {
        BrowseSection section = section();
        List<VideoGroup> oldGroups = new ArrayList<>();
        oldGroups.add(group(section, "", 0, "aaa"));
        oldGroups.add(group(section, "", 1, "bbb"));
        oldGroups.add(group(section, "", 2, "ccc"));
        Set<Integer> used = new HashSet<>();

        for (int position = 0; position < 4; position++) {
            int oldId = UtubotBrowseCache.findOldId(oldGroups, group(section, "", position, "new" + position), used);

            if (oldId != -1) {
                assertFalse(used.contains(oldId));
                used.add(oldId);
            }
        }

        assertEquals(3, used.size());
        assertEquals(-1, UtubotBrowseCache.findOldId(oldGroups, group(section, "", 9, "zzz"), used));
    }

    @Test
    public void anEmptyTitleIsNotMatchedByTitleAlone() {
        BrowseSection section = section();
        List<VideoGroup> oldGroups = Collections.singletonList(group(section, "", 0, "aaa"));

        assertEquals(-1, UtubotBrowseCache.findOldId(oldGroups, group(section, "", 3, "bbb")));
    }

    @Test
    public void aRowIsFoundByItsFirstVideoAmongRowsSharingATitle() {
        BrowseSection section = section();
        VideoGroup oldFirst = group(section, "Shorts", 0, "aaa");
        VideoGroup oldSecond = group(section, "Shorts", 1, "bbb");
        List<VideoGroup> oldGroups = new ArrayList<>();

        oldGroups.add(oldFirst);
        oldGroups.add(oldSecond);

        assertEquals(oldSecond.getId(), UtubotBrowseCache.findOldId(oldGroups, group(section, "Shorts", 5, "bbb"), Collections.<Integer>emptySet()));
    }

    @Test
    public void aMultiGridColumnReplacesOnlyItsPosition() {
        BrowseSection section = new BrowseSection(MediaGroup.TYPE_CHANNEL_UPLOADS, "Channels", BrowseSection.TYPE_MULTI_GRID, 0);
        VideoGroup column0 = group(section, "Channels", 0, "aaa");
        VideoGroup column1 = group(section, "Channels", 1, "bbb");
        List<VideoGroup> merged = UtubotBrowseCache.mergeByPosition(Collections.singletonList(column0), column1);

        assertEquals(2, merged.size());
        assertEquals(0, merged.get(0).getPosition());
        assertEquals(1, merged.get(1).getPosition());

        VideoGroup newColumn0 = group(section, "Channels", 0, "ccc");
        merged = UtubotBrowseCache.mergeByPosition(merged, newColumn0);

        assertEquals(2, merged.size());
        assertEquals("ccc", merged.get(0).getVideos().get(0).videoId);
        assertEquals("bbb", merged.get(1).getVideos().get(0).videoId);
    }

    @Test
    public void eachSectionKeepsItsOwnRefreshClock() {
        UtubotBrowseCache cache = new UtubotBrowseCache(mRoot);
        BrowseSection home = section();
        BrowseSection subscriptions = new BrowseSection(MediaGroup.TYPE_SUBSCRIPTIONS, "Subscriptions", BrowseSection.TYPE_GRID, 0);
        long now = 1_000_000;

        cache.save(home, Collections.singletonList(group(home, "Home", -1, "aaa")), IDENTITY, now);
        cache.save(subscriptions, Collections.singletonList(group(subscriptions, "Subscriptions", -1, "bbb")), IDENTITY, now - 20 * MINUTE);
        cache.markAttempt(home.getId(), now + MINUTE);

        assertEquals(UtubotBrowseCache.State.FRESH, cache.state(home.getId(), home.getType(), IDENTITY, now + 6 * MINUTE, 10));
        assertEquals(UtubotBrowseCache.State.STALE, cache.state(subscriptions.getId(), subscriptions.getType(), IDENTITY, now + 6 * MINUTE, 10));
    }

    @Test
    public void theAddedHomeRowMetadataSurvivesARestart() {
        BrowseSection section = section();
        VideoGroup channelRow = group(section, "Channel", 0, "aaa");
        channelRow.setAddedHomeRow(HomeRowsData.Row.TYPE_CHANNEL, "UC-channel");
        VideoGroup subscriptionsRow = group(section, "Subscriptions", 1, "bbb");
        subscriptionsRow.setAddedHomeRow(HomeRowsData.Row.TYPE_SUBSCRIPTIONS, null);

        new UtubotBrowseCache(mRoot).save(section, java.util.Arrays.asList(channelRow, subscriptionsRow, group(section, "Plain", 2, "ccc")),
                IDENTITY, 1_000_000);
        List<VideoGroup> groups = new UtubotBrowseCache(mRoot).groups(section, IDENTITY);

        assertNotNull(groups);
        assertEquals(HomeRowsData.Row.TYPE_CHANNEL, groups.get(0).getAddedHomeRowType());
        assertEquals("UC-channel", groups.get(0).getAddedHomeRowChannelId());
        assertEquals(HomeRowsData.Row.TYPE_SUBSCRIPTIONS, groups.get(1).getAddedHomeRowType());
        assertNull(groups.get(1).getAddedHomeRowChannelId());
        assertEquals(-1, groups.get(2).getAddedHomeRowType());
        assertNull(groups.get(2).getAddedHomeRowChannelId());
        // What the hide menu reads: a card of the added Subscriptions row is hidden from Subscriptions, not from Home
        assertEquals(MediaGroup.TYPE_SUBSCRIPTIONS, groups.get(1).getHiddenVideosSection());
    }

    @Test
    public void anEntryOfAnotherFormatVersionIsDropped() throws Exception {
        BrowseSection section = section();
        new UtubotBrowseCache(mRoot).save(section, Collections.singletonList(group(section, "Home", -1, "aaa")), IDENTITY, 1_000_000);
        File file = new File(mRoot, section.getId() + ".json");
        String json = new String(java.nio.file.Files.readAllBytes(file.toPath()), java.nio.charset.StandardCharsets.UTF_8);
        // An entry of the first format has no version (and none of the row metadata)
        java.nio.file.Files.write(file.toPath(), json.replaceAll("\"format_version\":\\d+,?", "").getBytes(java.nio.charset.StandardCharsets.UTF_8));

        UtubotBrowseCache restarted = new UtubotBrowseCache(mRoot);

        assertNull(restarted.groups(section, IDENTITY));
        assertFalse(file.exists());
    }

    @Test
    public void anEntryAboveTheCapIsDiscarded() {
        UtubotBrowseCache cache = new UtubotBrowseCache(mRoot);
        BrowseSection section = section();
        List<Video> videos = new ArrayList<>();

        for (int i = 0; i < 150; i++) {
            Video video = video("v" + i);
            video.description = text(4_096);
            videos.add(video);
        }

        VideoGroup group = VideoGroup.from(videos, section, -1);
        group.setId(1_000);
        group.setTitle("Home");

        cache.save(section, Collections.singletonList(group), IDENTITY, 1_000_000);

        assertNull(cache.groups(section, IDENTITY));
        assertEquals(0, cache.count());
        assertFalse(new File(mRoot, section.getId() + ".json").exists());
    }

    /**
     * The cards of the cache come without the page key of their row: scrolling past them waits for the background refresh.
     */
    @Test
    public void cachedGroupsHaveNoPageToContinue() {
        UtubotBrowseCache cache = new UtubotBrowseCache(mRoot);
        BrowseSection section = section();

        cache.save(section, Collections.singletonList(group(section, "Home", -1, "aaa", "bbb")), IDENTITY, 1_000_000);

        VideoGroup restored = cache.groups(section, IDENTITY).get(0);

        assertNull(restored.getMediaGroup());
        assertNull(restored.getNextPageKey());
    }

    @Test
    public void theCacheIsEmptyBeforeAnythingWasLoaded() {
        UtubotBrowseCache cache = new UtubotBrowseCache(mRoot);
        BrowseSection section = section();

        assertEquals(UtubotBrowseCache.State.MISSING, cache.state(section.getId(), section.getType(), IDENTITY, 1_000_000, 5));
        assertNull(cache.groups(section, IDENTITY));
        assertEquals(0, cache.count());
        assertFalse(new File(mRoot, section.getId() + ".json").exists());
    }

    private static BrowseSection section() {
        return new BrowseSection(MediaGroup.TYPE_HOME, "Home", BrowseSection.TYPE_ROW, 0);
    }

    private static BrowseSection section(int type, String title) {
        return new BrowseSection(MediaGroup.TYPE_USER_PLAYLISTS, title, type, 0);
    }

    private static VideoGroup group(BrowseSection section, String title, int position, String... videoIds) {
        List<Video> videos = new ArrayList<>();

        for (String videoId : videoIds) {
            videos.add(video(videoId));
        }

        VideoGroup group = VideoGroup.from(videos, section, position);
        group.setId(1_000 + position);
        group.setTitle(title);

        return group;
    }

    private static Video video(String videoId) {
        Video video = new Video();
        video.videoId = videoId;
        video.title = "Video " + videoId;
        video.author = "Channel " + videoId;
        video.badge = "1:00";

        return video;
    }

    private static String text(int length) {
        StringBuilder text = new StringBuilder(length);

        for (int i = 0; i < length; i++) {
            text.append((char) ('a' + i % 26));
        }

        return text.toString();
    }

    private static void clear(File root) {
        File[] files = root.listFiles();

        if (files != null) {
            for (File file : files) {
                assertTrue(file.delete());
            }
        }

        assertTrue(root.exists() || root.mkdirs());
    }
}
