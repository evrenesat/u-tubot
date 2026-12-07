package com.liskovsoft.smartyoutubetv2.common.app.presenters.settings;

import android.content.Context;

import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.SettingsItem;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.service.SidebarService;
import com.liskovsoft.smartyoutubetv2.common.misc.AppDataSourceManager;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class SettingsIndexBuilderTest {
    private static final Map<String, Integer> SECTION_FLOORS = new HashMap<>();
    static {
        SECTION_FLOORS.put("Player", 400);
        SECTION_FLOORS.put("System", 80);
        SECTION_FLOORS.put("User interface", 120);
        SECTION_FLOORS.put("Content Filtering", 60);
        SECTION_FLOORS.put("Search", 8);
    }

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
     * Every top-level settings row, except the search, has entries in the index under its own title, and each section has
     * at least its floor of entries (the floors are below the counts the walk gives, so a lost presenter shows up).
     */
    @Test
    public void everyTopLevelRowIsIndexed() {
        SettingsIndex index = SettingsIndexBuilder.build(mContext);
        String searchTitle = mContext.getString(R.string.utubot_settings_search);
        Map<String, Integer> counts = new HashMap<>();
        for (SettingsIndex.Entry entry : index.getEntries()) {
            String top = entry.path.isEmpty() ? entry.title : entry.path.split(" > ")[0];
            counts.merge(top, 1, Integer::sum);
        }

        for (SettingsItem item : AppDataSourceManager.instance().getSettingItems(mContext)) {
            if (item.title.equals(searchTitle)) {
                continue;
            }

            int count = 0;
            for (SettingsIndex.Entry entry : index.getEntries()) {
                if (entry.path.startsWith(item.title)) {
                    count++;
                }
            }

            assertTrue("No entries under " + item.title, count > 0);
            Integer floor = SECTION_FLOORS.get(item.title);
            if (floor != null) {
                assertTrue(item.title + " has " + count + " entries, floor " + floor, count >= floor);
            }
        }
    }

    /**
     * After the walk no backup dialog is held: its finish callback ran in record mode, so retrying backup workers see none
     */
    @Test
    public void walkReleasesTheBackupPresenter() {
        SettingsIndexBuilder.build(mContext);

        assertFalse(BackupSettingsPresenter.hasInstance());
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
