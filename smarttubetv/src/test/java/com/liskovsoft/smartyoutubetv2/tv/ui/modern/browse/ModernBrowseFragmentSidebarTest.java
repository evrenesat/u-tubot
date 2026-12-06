package com.liskovsoft.smartyoutubetv2.tv.ui.modern.browse;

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
 * The modern skin's More and Less (UTB-859): OK toggles, Back collapses first, leaving the rail collapses and the account item
 * cancels the usage timer. The fragment needs the whole TV app to run, so its source is read: each hook must be in its method.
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
    public void leavingTheRailCancelsTheTimerAndCollapses() throws Exception {
        String method = method(source(), "public void onFocusLeft()");

        assertTrue(method.contains("mPresenter.cancelSidebarUse();"));
        assertTrue(method.contains("mPresenter.collapseSidebar();"));
    }

    @Test
    public void theAccountItemMoreAndLessCancelTheTimer() throws Exception {
        assertTrue(method(source(), "public void onFocusOnNonSection()")
                .contains("mPresenter.cancelSidebarUse();"));
    }

    @Test
    public void theFragmentSaysItHidesUnusedSections() throws Exception {
        assertTrue(method(source(), "public boolean hidesUnusedSections()")
                .contains("return true;"));
    }
}
