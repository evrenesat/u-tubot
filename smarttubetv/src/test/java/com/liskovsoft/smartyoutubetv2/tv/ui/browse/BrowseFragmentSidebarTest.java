package com.liskovsoft.smartyoutubetv2.tv.ui.browse;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.ConscryptMode;

import java.io.File;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;

import static org.junit.Assert.assertTrue;

/**
 * The classic skin's More and Less (UTB-859): OK toggles, and the expanded sidebar collapses on Right and Back (Leanback's header
 * transition to the content) and on content focus. The fragment needs the whole TV app to run, so its source is read.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
@ConscryptMode(ConscryptMode.Mode.OFF)
public class BrowseFragmentSidebarTest {
    private static final String FRAGMENT = "smarttubetv/src/main/java/com/liskovsoft/smartyoutubetv2/tv/ui/browse/BrowseFragment.java";

    private static String source() throws Exception {
        File file = new File("../" + FRAGMENT);

        if (!file.exists()) {
            file = new File(FRAGMENT);
        }

        return new String(Files.readAllBytes(file.toPath()), StandardCharsets.UTF_8);
    }

    private static String method(String source, String signature) {
        int start = source.indexOf(signature);
        assertTrue(signature, start != -1);
        return source.substring(start, source.indexOf("\n    }\n", start));
    }

    @Test
    public void okOnMoreAndLessTogglesTheSidebar() throws Exception {
        String source = source();

        assertTrue(source.contains("UtubotSidebarUsage.isExpansionItem((int) headerId)"));
        assertTrue(source.contains("mBrowsePresenter.toggleSidebarExpansion();"));
    }

    @Test
    public void rightAndBackIntoTheContentCollapseTheSidebar() throws Exception {
        String source = source();

        assertTrue(source.contains("setBrowseTransitionListener(new BrowseTransitionListener()"));
        assertTrue(method(source, "public void onHeadersTransitionStart(boolean withHeaders)")
                .contains("if (!withHeaders) {\n                    mBrowsePresenter.collapseSidebar();"));
    }

    @Test
    public void contentFocusCollapsesTheSidebar() throws Exception {
        assertTrue(method(source(), "public void focusOnContent()").contains("mBrowsePresenter.collapseSidebar();"));
    }
}
