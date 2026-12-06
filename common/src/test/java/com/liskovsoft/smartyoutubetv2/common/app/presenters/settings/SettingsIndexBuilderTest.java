package com.liskovsoft.smartyoutubetv2.common.app.presenters.settings;

import android.content.Context;


import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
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
     * Every row a settings dialog shows is in the index. The walk reports each row it sees to the observer; a row the index
     * drops fails here.
     */
    @Test
    public void everyDialogRowIsIndexed() {
        List<String> seen = new ArrayList<>();
        SettingsIndex index = SettingsIndexBuilder.build(mContext, (dialogTitle, rowTitle) -> seen.add(dialogTitle + "\u0000" + rowTitle));

        Set<String> indexed = new HashSet<>();
        for (SettingsIndex.Entry entry : index.getEntries()) {
            indexed.add(entry.dialogTitle + "\u0000" + entry.rowTitle);
        }

        List<String> missing = new ArrayList<>();
        for (String row : seen) {
            if (!indexed.contains(row)) {
                missing.add(row);
            }
        }

        assertFalse(seen.isEmpty());
        assertTrue("Not indexed: " + missing, missing.isEmpty());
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
