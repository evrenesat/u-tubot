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
 * The dense Inbox list's selection and continuation (UTB-3550): a selected item restored from a copy matches by Video equality,
 * and selecting a row never continues the backend-only Inbox group (no YouTube continuation).
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
@ConscryptMode(ConscryptMode.Mode.OFF)
public class ModernInboxListViewTest {
    private static final String VIEW = "smarttubetv/src/main/java/com/liskovsoft/smartyoutubetv2/tv/ui/modern/browse/ModernInboxListView.java";

    private static String source() throws Exception {
        File file = new File("../" + VIEW);

        if (!file.exists()) {
            file = new File(VIEW);
        }

        return new String(Files.readAllBytes(file.toPath()), StandardCharsets.UTF_8);
    }

    private static String method(String source, String signature) {
        int start = source.indexOf(signature);
        assertTrue(signature, start != -1);
        return source.substring(start, source.indexOf("\n    }\n", start));
    }

    @Test
    public void restorePositionMatchesTheSelectedItemByVideoEquality() throws Exception {
        String method = method(source(), "private void restorePosition()");

        assertTrue("the pending item is looked up with indexOfAlt, not by reference", method.contains("mAdapter.indexOfAlt(mPendingItem)"));
        assertFalse(method.contains("mAdapter.indexOf(mPendingItem)"));
    }

    @Test
    public void theListCanShowTheSectionMessageAboveItsRows() throws Exception {
        String method = method(source(), "public void setMessage(@Nullable String message)");

        assertTrue("an empty message adds nothing", method.contains("TextUtils.isEmpty(message)"));
        assertTrue("the message is a TextView above the list", method.contains("addView(view, params)"));
        assertTrue("the rows move below the message", method.contains("mList.setPadding(contentLeft, offset + topMargin"));
    }

    @Test
    public void selectingARowNeverContinuesTheBackendInboxGroup() throws Exception {
        String method = method(source(), "private void onItemSelected(int position)");

        assertTrue(method.contains("mPresenter.onVideoItemSelected(video)"));
        assertFalse("no continuation is requested for the backend-only Inbox", method.contains("onScrollNearEnd"));
        assertFalse("no continuation is requested for the backend-only Inbox", method.contains("onScrollEnd"));
    }
}
