package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.view.KeyEvent;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.InboxItem;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.InboxKind;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.InboxVideo;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertSame;
import static org.junit.Assert.assertTrue;

/**
 * Next and previous between the Inbox results (u-tubot #223): the list order, the stop at the ends and the mark read.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotInboxNavigationTest {
    private final List<Video> mTiles = new ArrayList<>(Arrays.asList(
            tile(3, InboxKind.SUMMARY, "vid3"),
            tile(2, InboxKind.CUT, "vid2"),
            tile(1, InboxKind.RESEARCH, "vid1")));

    @Test
    public void nextIsTheFollowingTileAndPreviousTheOneBefore() {
        assertSame(mTiles.get(1), UtubotInboxNavigation.neighbour(mTiles, mTiles.get(0), UtubotInboxNavigation.NEXT));
        assertSame(mTiles.get(2), UtubotInboxNavigation.neighbour(mTiles, mTiles.get(1), UtubotInboxNavigation.NEXT));
        assertSame(mTiles.get(0), UtubotInboxNavigation.neighbour(mTiles, mTiles.get(1), UtubotInboxNavigation.PREVIOUS));
    }

    @Test
    public void theMoveStopsAtTheEnds() {
        assertNull(UtubotInboxNavigation.neighbour(mTiles, mTiles.get(2), UtubotInboxNavigation.NEXT));
        assertNull(UtubotInboxNavigation.neighbour(mTiles, mTiles.get(0), UtubotInboxNavigation.PREVIOUS));
    }

    @Test
    public void aTileOutsideTheListOrAWrongStepMovesNowhere() {
        Video outside = tile(9, InboxKind.CUT, "vid9");

        assertNull(UtubotInboxNavigation.neighbour(mTiles, outside, UtubotInboxNavigation.NEXT));
        assertNull(UtubotInboxNavigation.neighbour(mTiles, mTiles.get(1), UtubotInboxNavigation.NONE));
        assertNull(UtubotInboxNavigation.neighbour(null, mTiles.get(1), UtubotInboxNavigation.NEXT));
    }

    @Test
    public void aNormalCardHasNoInboxNeighbour() {
        Video card = new Video();
        card.videoId = "vid2";

        assertNull(UtubotInboxNavigation.neighbour(mTiles, card, UtubotInboxNavigation.NEXT));
        assertTrue(!UtubotInboxNavigation.isInboxTile(card));
    }

    @Test
    public void theKeysAreMediaAndChannelKeys() {
        assertEquals(UtubotInboxNavigation.NEXT, UtubotInboxNavigation.stepOf(KeyEvent.KEYCODE_MEDIA_NEXT));
        assertEquals(UtubotInboxNavigation.NEXT, UtubotInboxNavigation.stepOf(KeyEvent.KEYCODE_CHANNEL_DOWN));
        assertEquals(UtubotInboxNavigation.PREVIOUS, UtubotInboxNavigation.stepOf(KeyEvent.KEYCODE_MEDIA_PREVIOUS));
        assertEquals(UtubotInboxNavigation.PREVIOUS, UtubotInboxNavigation.stepOf(KeyEvent.KEYCODE_CHANNEL_UP));
        assertEquals(UtubotInboxNavigation.NONE, UtubotInboxNavigation.stepOf(KeyEvent.KEYCODE_DPAD_DOWN));
    }

    @Test
    public void groupedTilesStepBetweenVideosNotBetweenTheirResults() {
        Video first = groupedTile("vid3", groupedItem(9, InboxKind.CUT, "vid3", "cut3"),
                groupedItem(8, InboxKind.SUMMARY, "vid3", "kw-x"));
        Video second = groupedTile("vid2", groupedItem(2, InboxKind.RESEARCH, "vid2", "en"));
        List<Video> tiles = new ArrayList<>(Arrays.asList(first, second));

        assertSame(second, UtubotInboxNavigation.neighbour(tiles, first, UtubotInboxNavigation.NEXT));
        assertSame(first, UtubotInboxNavigation.neighbour(tiles, second, UtubotInboxNavigation.PREVIOUS));
    }

    @Test
    public void landingOnAGroupedTileMarksOnlyItsPrimaryResultRead() {
        Video tile = groupedTile("vid3", groupedItem(9, InboxKind.CUT, "vid3", "cut3"),
                groupedItem(8, InboxKind.SUMMARY, "vid3", "kw-x"));

        assertEquals(Collections.singletonList(9L), UtubotInboxNavigation.idsToMarkRead(tile));
    }

    @Test
    public void theLandedResultIsMarkedReadAndOnlyAnInboxResultIs() {
        assertEquals(Collections.singletonList(2L), UtubotInboxNavigation.idsToMarkRead(mTiles.get(1)));
        assertTrue(UtubotInboxNavigation.idsToMarkRead(new Video()).isEmpty());
        assertTrue(UtubotInboxNavigation.idsToMarkRead(null).isEmpty());
    }

    private static Video groupedTile(String videoId, InboxItem... items) {
        InboxVideo tile = new InboxVideo();
        tile.videoId = videoId;
        tile.results = Arrays.asList(items);

        Video video = new Video();
        video.videoId = videoId;
        video.inboxVideo = tile;
        video.inboxKind = items[0].kind;
        video.inboxId = items[0].id;

        return video;
    }

    private static InboxItem groupedItem(long id, String kind, String videoId, String resultId) {
        InboxItem item = new InboxItem();
        item.id = id;
        item.kind = kind;
        item.videoId = videoId;
        item.resultId = resultId;

        return item;
    }

    private static Video tile(long id, String kind, String videoId) {
        Video video = new Video();
        video.inboxId = id;
        video.inboxKind = kind;
        video.videoId = videoId;

        return video;
    }
}
