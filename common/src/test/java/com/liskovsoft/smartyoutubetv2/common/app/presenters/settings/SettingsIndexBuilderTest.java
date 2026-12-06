package com.liskovsoft.smartyoutubetv2.common.app.presenters.settings;

import android.content.Context;

import com.liskovsoft.smartyoutubetv2.common.app.presenters.service.SidebarService;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class SettingsIndexBuilderTest {
    private final Context mContext = RuntimeEnvironment.getApplication();

    @Test
    public void indexHasTheHomeRefreshPeriod() {
        SettingsIndex index = SettingsIndexBuilder.build(mContext);

        assertTrue(hasEntryWithDialog(index, "Browse refresh", "System > General"));
    }

    @Test
    public void helpTextOfTheRefreshPeriodIsSearchable() {
        SettingsIndex index = SettingsIndexBuilder.build(mContext);

        List<SettingsIndex.Entry> ranked = SettingsSearch.rank("refresh", index.getEntries());

        assertTrue(ranked.size() > 0);
    }

    @Test
    public void everyEntryHasAPathToItsDialog() {
        SettingsIndex index = SettingsIndexBuilder.build(mContext);

        assertFalse(index.isEmpty());
        for (SettingsIndex.Entry entry : index.getEntries()) {
            assertNotNull(entry.title);
            assertNotNull(entry.dialogTitle);
            assertFalse(entry.openSteps.isEmpty());
        }
    }

    /**
     * Every option a settings dialog shows is in the index. The count of the options comes from the dialogs the walk
     * recorded (the presenters' own rows), not from the index; the index must have one entry for each.
     */
    @Test
    public void everyDialogRowIsIndexed() {
        List<String> shown = new ArrayList<>();
        List<String> failures = new ArrayList<>();
        SettingsIndex index = SettingsIndexBuilder.build(mContext, new SettingsIndexBuilder.Listener() {
            @Override
            public void onOption(String dialogTitle, String rowTitle) {
                if (rowTitle != null) {
                    shown.add(dialogTitle + "\u0000" + rowTitle);
                }
            }

            @Override
            public void onFailure(String rowTitle, RuntimeException error) {
                failures.add(rowTitle + ": " + error);
            }
        });

        Map<String, Integer> indexed = new HashMap<>();
        for (SettingsIndex.Entry entry : index.getEntries()) {
            indexed.merge(entry.dialogTitle + "\u0000" + entry.rowTitle, 1, Integer::sum);
        }

        Map<String, Integer> expected = new HashMap<>();
        for (String row : shown) {
            expected.merge(row, 1, Integer::sum);
        }

        assertTrue("Presenters failed: " + failures, failures.isEmpty());
        assertFalse(shown.isEmpty());
        assertEquals("Rows not indexed", expected, indexed);
    }

    /**
     * The walk fails the test on any presenter that throws, instead of skipping it
     */
    @Test
    public void noPresenterThrowsWhileWalking() {
        List<String> failures = new ArrayList<>();
        SettingsIndexBuilder.build(mContext, new SettingsIndexBuilder.Listener() {
            @Override
            public void onOption(String dialogTitle, String rowTitle) {
            }

            @Override
            public void onFailure(String rowTitle, RuntimeException error) {
                failures.add(rowTitle + ": " + error);
            }
        });

        assertTrue("Presenters failed: " + failures, failures.isEmpty());
    }

    /**
     * The walk leaves no sidebar behind: the one it made is gone, so it doesn't write into another test's profile
     */
    @Test
    public void walkDoesNotKeepTheSidebarItMade() {
        SidebarService.discardInstance();

        SettingsIndexBuilder.build(mContext);

        assertNull(SidebarService.peekInstance());
    }

    private static boolean hasEntryWithDialog(SettingsIndex index, String dialogTitle, String path) {
        for (SettingsIndex.Entry entry : index.getEntries()) {
            if (entry.dialogTitle.equals(dialogTitle) && entry.path.equals(path)) {
                return true;
            }
        }

        return false;
    }
}
