package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;

import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.BrowseSection;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.VideoGroup;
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

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

/**
 * The Later section's tiles: the waiting, processing and ready groups in one grid, with the state (and a ready video's results) under
 * the title, and only the tiles of the Later section are later cards.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotLaterSectionTest {
    private final Context mContext = RuntimeEnvironment.getApplication();

    @Test
    public void waitingAndProcessingTilesSayWhereTheWorkStands() {
        assertEquals("Waiting", UtubotLaterSection.stateText(mContext, video(ShelfState.WAITING), ShelfState.WAITING));
        assertEquals("Processing", UtubotLaterSection.stateText(mContext, video(ShelfState.PROCESSING), ShelfState.PROCESSING));

        ShelfVideo processing = video(ShelfState.PROCESSING);
        processing.progress = 0.4;
        assertEquals("Processing · 40%", UtubotLaterSection.stateText(mContext, processing, ShelfState.PROCESSING));
    }

    @Test
    public void aReadyTileSaysWhichResultsItHasInTheContractsOrder() {
        ShelfVideo ready = video(ShelfState.READY);
        ready.summary = true;
        ready.captions = true;
        ready.cuts = true;
        ready.research = true;

        assertEquals("Ready · Summary, HQ captions, Director's cut, Research",
                UtubotLaterSection.stateText(mContext, ready, ShelfState.READY));

        ready.summary = false;
        ready.captions = false;
        ready.research = false;
        assertEquals("Ready · Director's cut", UtubotLaterSection.stateText(mContext, ready, ShelfState.READY));
    }

    @Test
    public void aReadyTileWithoutAResultSaysOnlyReady() {
        assertEquals("Ready", UtubotLaterSection.stateText(mContext, video(ShelfState.READY), ShelfState.READY));
    }

    @Test
    public void anItemWithoutAStateTakesItsGroupsState() {
        ShelfVideo video = video(null);
        assertEquals("Processing", UtubotLaterSection.stateText(mContext, video, ShelfState.PROCESSING));
    }

    @Test
    public void theTileCarriesTheVideoItsStateResultsAndLength() {
        ShelfVideo item = video(ShelfState.READY);
        item.title = "A video";
        item.thumbnail = "https://i.ytimg.com/vi/dQw4w9WgXcQ/mqdefault.jpg";
        item.durationS = 302;
        item.summary = true;
        item.captions = true;
        item.cuts = true;
        item.research = true;

        Video video = UtubotLaterSection.toVideo(mContext, item, ShelfState.READY);

        assertEquals("dQw4w9WgXcQ", video.videoId);
        assertEquals("A video", video.title);
        assertEquals("https://i.ytimg.com/vi/dQw4w9WgXcQ/mqdefault.jpg", video.cardImageUrl);
        assertEquals(ShelfState.READY, video.shelfState);
        assertTrue(video.shelfSummary);
        assertTrue(video.shelfCaptions);
        assertTrue(video.shelfCuts);
        assertTrue(video.shelfResearch);
        assertEquals("5:02", video.badge);
        assertEquals("Ready · Summary, HQ captions, Director's cut, Research", video.secondTitle.toString());
    }

    @Test
    public void theTileTitleFallsBackToTheVideoIdAndAnUnknownLengthHasNoBadge() {
        ShelfVideo item = video(ShelfState.WAITING);
        item.title = null;

        Video video = UtubotLaterSection.toVideo(mContext, item, ShelfState.WAITING);

        assertEquals("dQw4w9WgXcQ", video.title);
        assertNull(video.badge);
    }

    @Test
    public void theGroupFlattensTheWaitingProcessingAndReadyGroupsInOrder() {
        BrowseSection section = new BrowseSection(UtubotLaterSection.ID, mContext.getString(R.string.utubot_later_title),
                BrowseSection.TYPE_GRID, 0);
        ShelfList list = new ShelfList();
        list.groups = Arrays.asList(group(ShelfState.WAITING, "waiting-1"), group(ShelfState.PROCESSING, "processing-1"),
                group(ShelfState.READY, "ready-1"));

        VideoGroup group = UtubotLaterSection.toGroup(mContext, section, list);

        assertEquals(UtubotLaterSection.ID, group.getSection().getId());
        assertEquals(mContext.getString(R.string.utubot_later_title), group.getTitle());
        assertEquals(3, group.getVideos().size());
        assertEquals("waiting-1", group.getVideos().get(0).videoId);
        assertEquals(ShelfState.WAITING, group.getVideos().get(0).shelfState);
        assertEquals("processing-1", group.getVideos().get(1).videoId);
        assertEquals(ShelfState.PROCESSING, group.getVideos().get(1).shelfState);
        assertEquals("ready-1", group.getVideos().get(2).videoId);
        assertEquals(ShelfState.READY, group.getVideos().get(2).shelfState);
    }

    @Test
    public void onlyTheLaterTilesAreLaterCards() {
        BrowseSection later = new BrowseSection(UtubotLaterSection.ID, "Later", BrowseSection.TYPE_GRID, 0);
        VideoGroup group = UtubotLaterSection.toGroup(mContext, later, shelfList());

        assertTrue(UtubotLaterOpen.isLater(group.getVideos().get(0)));
        assertFalse(UtubotLaterOpen.isLater(new Video()));
        assertFalse(UtubotLaterOpen.isLater(null));
    }

    private static ShelfVideo video(String state) {
        ShelfVideo item = new ShelfVideo();
        item.videoId = "dQw4w9WgXcQ";
        item.state = state;
        return item;
    }

    private static ShelfGroup group(String state, String videoId) {
        ShelfGroup group = new ShelfGroup();
        group.state = state;
        ShelfVideo video = video(state);
        video.videoId = videoId;
        group.videos = Collections.singletonList(video);
        return group;
    }

    private static ShelfList shelfList() {
        ShelfList list = new ShelfList();
        list.groups = new ArrayList<>(Collections.singletonList(group(ShelfState.WAITING, "dQw4w9WgXcQ")));
        return list;
    }
}
