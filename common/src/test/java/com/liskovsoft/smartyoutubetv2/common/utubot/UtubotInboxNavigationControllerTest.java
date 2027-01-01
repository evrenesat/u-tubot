package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;
import android.view.KeyEvent;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.VideoGroup;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.PlaybackPresenter;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.InboxItem;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.InboxVideo;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.InboxKind;

import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import java.lang.reflect.Field;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertSame;
import static org.junit.Assert.assertTrue;

/**
 * The player's next/previous between the Inbox results (u-tubot #270): a step key from a playing Inbox result moves to the
 * neighbour, which opens like any other Inbox result; a step key elsewhere passes through unchanged.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotInboxNavigationControllerTest {
    private static final String CUT = "aaaaaaaaaaa";
    private static final String RESEARCH = "bbbbbbbbbbb";
    private static final String CAPTIONS = "ddddddddddd";
    private static final String PLAIN = "ccccccccccc";
    private Context mContext;
    private TestController mController;

    @Before
    public void setUp() throws Exception {
        mContext = RuntimeEnvironment.getApplication();
        UtubotSettings.instance(mContext).setUrl("http://127.0.0.1:9");
        UtubotUiHost.setResumedHost(null);
        UtubotUiHost.setPlayerScreen(false);
        drainRequests();
        resetCaptions();
        mController = new TestController();
        mController.attach(mContext);
    }

    @Test
    public void aStepFromThePlayingResultMovesToTheNeighbourAndOpensIt() {
        Video current = cutTile(CUT, 3);
        remember(Arrays.asList(current, researchTile(RESEARCH, 2)), current);

        assertTrue("the next key moves to the research neighbour", mController.onKeyDown(KeyEvent.KEYCODE_MEDIA_NEXT));
        UtubotOpenRequests.Request request = UtubotUiHost.take();

        assertTrue("the research neighbour shows its answer", request != null && request.kind == UtubotOpenRequests.Kind.ANSWER);
        assertFalse("the research result is the last tile: the next step goes nowhere",
                mController.onKeyDown(KeyEvent.KEYCODE_MEDIA_NEXT));
    }

    @Test
    public void thePreviousKeyMovesToThePreviousNeighbour() {
        Video current = researchTile(RESEARCH, 2);
        remember(Arrays.asList(cutTile(CUT, 3), current), current);

        assertTrue("the previous key moves to the previous cut neighbour", mController.onKeyDown(KeyEvent.KEYCODE_CHANNEL_UP));
    }

    @Test
    public void aStepToAGroupedResearchTileShowsItsFirstResultNotItsPanel() {
        Video current = groupedTile(CUT, 3, InboxKind.CUT, groupedItem(4, InboxKind.SUMMARY, CUT));
        Video next = groupedTile(RESEARCH, 2, InboxKind.RESEARCH, groupedItem(5, InboxKind.SUMMARY, RESEARCH));
        remember(Arrays.asList(current, next), current);

        assertTrue("the next key moves to the grouped research tile", mController.onKeyDown(KeyEvent.KEYCODE_MEDIA_NEXT));
        UtubotOpenRequests.Request request = UtubotUiHost.take();

        assertTrue("the grouped tile opens its research result", request != null && request.kind == UtubotOpenRequests.Kind.ANSWER);
        assertSame(next, request.video);
    }

    @Test
    public void aStepToAGroupedSummaryTileRequestsItsPrimaryPromptKey() {
        Video current = groupedTile(CUT, 3, InboxKind.CUT, groupedItem(4, InboxKind.SUMMARY, CUT));
        Video next = groupedTile(RESEARCH, 2, InboxKind.SUMMARY, groupedItem(5, InboxKind.SUMMARY, RESEARCH));
        next.inboxVideo.results.get(0).promptKey = "builtin/takeaways";
        remember(Arrays.asList(current, next), current);

        assertTrue("the next key moves to the grouped summary tile", mController.onKeyDown(KeyEvent.KEYCODE_MEDIA_NEXT));
        UtubotOpenRequests.Request request = UtubotUiHost.take();

        assertTrue("the grouped tile opens its summary result", request != null && request.kind == UtubotOpenRequests.Kind.SUMMARY);
        assertSame(next, request.video);
        assertEquals("builtin/takeaways", request.item.promptKey);
    }

    @Test
    public void aStepToAGroupedCutTileOpensTheVideoNotItsPanel() {
        Video current = groupedTile(RESEARCH, 3, InboxKind.RESEARCH, groupedItem(4, InboxKind.SUMMARY, RESEARCH));
        Video next = groupedTile(CUT, 2, InboxKind.CUT, groupedItem(5, InboxKind.SUMMARY, CUT));
        remember(Arrays.asList(current, next), current);

        assertTrue("the next key moves to the grouped cut tile", mController.onKeyDown(KeyEvent.KEYCODE_MEDIA_NEXT));

        assertNull("no side panel request is posted for a grouped tile landed on by a step key", UtubotUiHost.take());
        assertSame("the landed tile's cut plays", next, PlaybackPresenter.instance(mContext).getVideo());
    }

    @Test
    public void aStepToAGroupedCaptionTileOpensTheVideoWithItsCaptionsNotItsPanel() throws Exception {
        Video current = groupedTile(CUT, 3, InboxKind.CUT, groupedItem(4, InboxKind.SUMMARY, CUT));
        Video next = groupedTile(CAPTIONS, 2, InboxKind.CAPTIONS, groupedItem(5, InboxKind.SUMMARY, CAPTIONS));
        remember(Arrays.asList(current, next), current);

        assertTrue("the next key moves to the grouped caption tile", mController.onKeyDown(KeyEvent.KEYCODE_MEDIA_NEXT));

        assertNull("no side panel request is posted for a grouped tile landed on by a step key", UtubotUiHost.take());
        assertEquals(next.videoId, captionsVideo());
        assertSame("the landed tile's video plays", next, PlaybackPresenter.instance(mContext).getVideo());
    }

    @Test
    public void aStepFromANonInboxResultPassesThrough() {
        Video current = plainTile(PLAIN);
        remember(Arrays.asList(current, researchTile(RESEARCH, 2)), current);

        assertFalse(mController.onKeyDown(KeyEvent.KEYCODE_MEDIA_NEXT));
        assertNull(UtubotUiHost.take());
    }

    @Test
    public void aNonStepKeyPassesThrough() {
        Video current = cutTile(CUT, 3);
        remember(Arrays.asList(current, researchTile(RESEARCH, 2)), current);

        assertFalse(mController.onKeyDown(KeyEvent.KEYCODE_DPAD_RIGHT));
        assertNull(UtubotUiHost.take());
    }

    private void remember(List<Video> tiles, Video current) {
        VideoGroup group = VideoGroup.from(tiles);

        for (Video tile : tiles) {
            tile.setGroup(group);
        }

        UtubotManager.instance(mContext).rememberInboxOpen(current);
    }

    private static Video cutTile(String videoId, long id) {
        Video video = new Video();
        video.videoId = videoId;
        video.inboxId = id;
        video.inboxKind = InboxKind.CUT;
        return video;
    }

    private static Video researchTile(String videoId, long id) {
        Video video = new Video();
        video.videoId = videoId;
        video.inboxId = id;
        video.inboxKind = InboxKind.RESEARCH;
        return video;
    }

    private static Video groupedTile(String videoId, long primaryId, String primaryKind, InboxItem... extra) {
        InboxItem primary = groupedItem(primaryId, primaryKind, videoId);
        List<InboxItem> results = new ArrayList<>();
        results.add(primary);
        results.addAll(Arrays.asList(extra));

        InboxVideo tile = new InboxVideo();
        tile.videoId = videoId;
        tile.results = results;

        Video video = new Video();
        video.videoId = videoId;
        video.inboxVideo = tile;
        video.inboxKind = primaryKind;
        video.inboxId = primaryId;
        return video;
    }

    private static InboxItem groupedItem(long id, String kind, String videoId) {
        InboxItem item = new InboxItem();
        item.id = id;
        item.kind = kind;
        item.videoId = videoId;
        item.resultId = kind.equals(InboxKind.RESEARCH) || kind.equals(InboxKind.CAPTIONS) ? "en" : "cut1";
        return item;
    }

    private static Video plainTile(String videoId) {
        Video video = new Video();
        video.videoId = videoId;
        return video;
    }

    private static String captionsVideo() throws Exception {
        Field field = UtubotCaptionsOpen.class.getDeclaredField("sVideoId");
        field.setAccessible(true);
        return (String) field.get(null);
    }

    private static void resetCaptions() throws Exception {
        Field field = UtubotCaptionsOpen.class.getDeclaredField("sVideoId");
        field.setAccessible(true);
        field.set(null, null);
    }

    private static void drainRequests() {
        while (UtubotUiHost.take() != null) {
            // nothing more to drain
        }
    }

    private static final class TestController extends UtubotInboxNavigationController {
        void attach(Context context) {
            setAltContext(context);
        }
    }
}
