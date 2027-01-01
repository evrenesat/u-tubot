package com.liskovsoft.smartyoutubetv2.tv.presenter;

import android.app.Application;
import android.content.Context;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.BrowseSection;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.VideoGroup;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotInboxSection;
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
import org.robolectric.annotation.ConscryptMode;

import java.util.Collections;
import java.util.List;

import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

/**
 * The "Also looked at" heading follows the tile's part marker (UTB-3550): a deliberate tile that only has a ready summary plus a
 * pending user cut gets no heading, and the quiet summary rows below it do.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28, application = Application.class)
@ConscryptMode(ConscryptMode.Mode.OFF)
public class InboxRowPresenterHeadingTest {
    @Test
    public void aDeliberateSummaryTileWithAPendingCutGetsNoHeadingAndTheQuietRowsBelowDo() {
        Context context = RuntimeEnvironment.getApplication();
        BrowseSection section = new BrowseSection(UtubotInboxSection.ID, context.getString(
                com.liskovsoft.smartyoutubetv2.common.R.string.utubot_inbox_title), BrowseSection.TYPE_LIST, 0);
        InboxVideoList list = new InboxVideoList();
        InboxVideo deliberate = tile("vid1", 10.0, true);
        deliberate.results = Collections.singletonList(summary("s1"));
        InboxPending cut = new InboxPending();
        cut.kind = InboxKind.CUT;
        cut.state = "processing";
        cut.progress = 0.7f;
        cut.label = "Only the demo";
        deliberate.pending = Collections.singletonList(cut);
        InboxVideo quiet = tile("vid2", 20.0, true);
        quiet.results = Collections.singletonList(summary("s2"));
        list.videos = Collections.singletonList(deliberate);
        list.alsoLookedAt = Collections.singletonList(quiet);

        VideoGroup group = UtubotInboxSection.toGroup(context, section, list);
        List<Video> rows = group.getVideos();

        assertFalse("no Also looked at heading above a deliberate pending tile",
                InboxRowPresenter.showsAlsoLookedAtHeading(rows.get(0), rows));
        assertTrue("the quiet summary row below deliberate work gets the heading",
                InboxRowPresenter.showsAlsoLookedAtHeading(rows.get(1), rows));
    }

    private static InboxVideo tile(String videoId, double createdAt, boolean unread) {
        InboxVideo tile = new InboxVideo();
        tile.videoId = videoId;
        tile.createdAt = createdAt;
        tile.unread = unread;
        return tile;
    }

    private static InboxItem summary(String resultId) {
        InboxItem item = new InboxItem();
        item.id = 2;
        item.videoId = "vid";
        item.kind = InboxKind.SUMMARY;
        item.resultId = resultId;
        return item;
    }
}
