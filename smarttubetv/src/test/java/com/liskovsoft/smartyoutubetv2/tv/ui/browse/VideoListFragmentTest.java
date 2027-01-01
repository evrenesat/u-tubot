package com.liskovsoft.smartyoutubetv2.tv.ui.browse;

import androidx.fragment.app.Fragment;
import androidx.leanback.widget.Row;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.BrowseSection;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotInboxSection;
import com.liskovsoft.smartyoutubetv2.tv.ui.browse.video.VideoListFragment;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.ConscryptMode;

import java.io.File;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;

import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

/**
 * The classic skin's Inbox dense list (UTB-3550): TYPE_LIST builds the dense list fragment, which shares the dense row presenter
 * and never asks YouTube continuation for the backend-only Inbox group.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
@ConscryptMode(ConscryptMode.Mode.OFF)
public class VideoListFragmentTest {
    private static final String LIST = "smarttubetv/src/main/java/com/liskovsoft/smartyoutubetv2/tv/ui/browse/video/VideoListFragment.java";
    private static final String PRESENTER = "smarttubetv/src/main/java/com/liskovsoft/smartyoutubetv2/tv/presenter/InboxRowPresenter.java";

    private static String source(String path) throws Exception {
        File file = new File("../" + path);

        if (!file.exists()) {
            file = new File(path);
        }

        return new String(Files.readAllBytes(file.toPath()), StandardCharsets.UTF_8);
    }

    @Test
    public void theClassicFactoryBuildsTheDenseListForTypeList() {
        BrowseSection inbox = new BrowseSection(UtubotInboxSection.ID, "Inbox", BrowseSection.TYPE_LIST, 0);
        Row row = new Row(new SectionHeaderItem(inbox));

        Fragment fragment = new BrowseSectionFragmentFactory().createFragment(row);

        assertTrue(fragment instanceof VideoListFragment);
    }

    @Test
    public void theClassicListUsesTheDenseRowPresenterAndNeverContinuesTheInboxGroup() throws Exception {
        String source = source(LIST);

        assertTrue("the classic list uses the shared dense row presenter", source.contains("new InboxRowPresenter"));
        assertFalse("no continuation is requested for the backend-only Inbox", source.contains("onScrollNearEnd"));
        assertFalse("no continuation is requested for the backend-only Inbox", source.contains("onScrollEnd"));
    }

    @Test
    public void theDenseRowPresenterShowsChannelLengthReadyWhenAndPendingProgress() throws Exception {
        String source = source(PRESENTER);

        assertTrue(source.contains("R.layout.modern_inbox_row"));
        assertTrue(source.contains("R.id.modern_inbox_meta"));
        assertTrue(source.contains("R.id.modern_inbox_ready"));
        assertTrue(source.contains("video.badge"));
        assertTrue(source.contains("UtubotInboxSection.whenText"));
        assertTrue("what is ready includes the pending progress through the tile line", source.contains("video.secondTitle"));
    }
}
