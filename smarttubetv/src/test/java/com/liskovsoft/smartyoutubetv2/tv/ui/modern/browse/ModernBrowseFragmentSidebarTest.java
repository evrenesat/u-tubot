package com.liskovsoft.smartyoutubetv2.tv.ui.modern.browse;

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
 * The modern skin's More and Less (UTB-859) and the use count (UTB-1035): OK toggles, Back collapses first, leaving the rail
 * collapses, and a section counts on entering its content or on OK, never on a rail focus. The fragment needs the whole TV app to run, so its source is read: each hook must be in its method.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
@ConscryptMode(ConscryptMode.Mode.OFF)
public class ModernBrowseFragmentSidebarTest {
    private static final String FRAGMENT = "smarttubetv/src/main/java/com/liskovsoft/smartyoutubetv2/tv/ui/modern/browse/ModernBrowseFragment.java";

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
        assertTrue(method(source(), "public void onSectionClicked(int sectionId)")
                .contains("mPresenter.toggleSidebarExpansion();"));
    }

    @Test
    public void backCollapsesTheSidebarFirst() throws Exception {
        assertTrue(method(source(), "public boolean onBackPressed()")
                .contains("mPresenter.collapseSidebar()"));
    }

    @Test
    public void leavingTheRailCollapses() throws Exception {
        assertTrue(method(source(), "public void onFocusLeft()")
                .contains("mPresenter.collapseSidebar();"));
    }

    /** A section counts only when the viewer enters its content (DPAD_RIGHT from the rail) or opens it (OK), never on a rail focus */
    @Test
    public void enteringTheContentCountsTheSection() throws Exception {
        assertTrue(method(source(), "private boolean routeKey(int keyCode)")
                .contains("mPresenter.onSidebarSectionEntered(mSectionId);"));
    }

    @Test
    public void okOnASectionCountsIt() throws Exception {
        assertTrue(method(source(), "public void onSectionClicked(int sectionId)")
                .contains("mPresenter.onSidebarSectionEntered(sectionId);"));
    }

    @Test
    public void aRailFocusDoesNotCountASection() throws Exception {
        String method = method(source(), "public void onSectionFocused(int sectionId)");

        assertFalse(method.contains("onSidebarSectionEntered"));
    }

    /** The modern Inbox list shows its section message like the grid does */
    @Test
    public void theInboxListShowsItsSectionMessage() throws Exception {
        String method = method(source(), "private ModernSection createSection(BrowseSection section)");
        assertTrue("TYPE_LIST builds the dense Inbox list", method.contains("new ModernInboxListView(context, mPresenter)"));
        assertTrue("the list gets the section message", method.contains("list.setMessage(section.getMessage())"));
    }

    @Test
    public void theFragmentSaysItHidesUnusedSections() throws Exception {
        assertTrue(method(source(), "public boolean hidesUnusedSections()")
                .contains("return true;"));
    }
}
