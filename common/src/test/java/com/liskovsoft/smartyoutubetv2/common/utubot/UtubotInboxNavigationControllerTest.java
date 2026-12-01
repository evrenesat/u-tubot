package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;
import android.view.KeyEvent;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.VideoGroup;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.InboxKind;

import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import java.util.Arrays;
import java.util.List;

import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNull;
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

    private static Video plainTile(String videoId) {
        Video video = new Video();
        video.videoId = videoId;
        return video;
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
