package com.liskovsoft.smartyoutubetv2.common.app.presenters.settings;

import android.content.Context;

import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.SettingsItem;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.AppDialogPresenter;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.SettingsCardsPresenter;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.service.SidebarService;
import com.liskovsoft.smartyoutubetv2.common.misc.AppDataSourceManager;
import com.liskovsoft.smartyoutubetv2.common.prefs.SearchData;

import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class SettingsIndexWalkTest {
    private final Context mContext = RuntimeEnvironment.getApplication();

    private SettingsIndexWalker.Snapshot mState;

    @Before
    public void setUp() {
        mState = SettingsIndexWalker.resetState(RuntimeEnvironment.getApplication());
    }

    @After
    public void tearDown() {
        mState.restore();
    }

    @Test
    public void indexHasTheHomeRefreshPeriod() {
        SettingsIndex index = SettingsIndexWalker.walk(mContext);

        assertTrue(hasEntryWithDialog(index, "Browse refresh", "System > General"));
    }

    @Test
    public void everyEntryHasAPathToItsDialog() {
        SettingsIndex index = SettingsIndexWalker.walk(mContext);

        assertFalse(index.isEmpty());
        for (SettingsIndex.Entry entry : index.getEntries()) {
            assertNotNull(entry.title);
            assertNotNull(entry.dialogTitle);
            assertFalse(entry.steps.isEmpty());
        }
    }

    /**
     * Every top-level settings row, except the search, has entries in the index under its own name
     */
    @Test
    public void everyTopLevelRowIsIndexed() {
        SettingsIndex index = SettingsIndexWalker.walk(mContext);
        String searchTitle = mContext.getString(R.string.utubot_settings_search);

        for (SettingsItem item : AppDataSourceManager.instance().getSettingItems(mContext)) {
            if (item.title.equals(searchTitle)) {
                continue;
            }

            assertTrue("No entries under " + item.title, countUnder(index, item.title) > 0);
        }
    }

    /**
     * The walk leaves no backup dialog held: its finish callback ran in record mode
     */
    @Test
    public void walkReleasesTheBackupPresenter() {
        SettingsIndexWalker.walk(mContext);

        assertFalse(BackupSettingsPresenter.hasInstance());
    }

    /**
     * With the search history off the walk must not clear it
     */
    @Test
    public void walkWithSearchHistoryDisabledKeepsTheSearchSettings() {
        SearchData searchData = SearchData.instance(mContext);
        searchData.setSearchHistoryDisabled(true);
        try {
            SettingsIndex index = SettingsIndexWalker.walk(mContext);

            assertTrue(countUnder(index, mContext.getString(R.string.settings_search)) > 0);
            assertTrue(searchData.isSearchHistoryDisabled());
            assertFalse(AppDialogPresenter.instance(mContext).isRecording());
        } finally {
            searchData.setSearchHistoryDisabled(false);
        }
    }

    /**
     * The walk leaves no sidebar behind: the one it made is gone, so it doesn't write into another test's profile
     */
    @Test
    public void walkDoesNotKeepTheSidebarItMade() {
        SidebarService.discardInstance();

        SettingsIndexWalker.walk(mContext);

        assertNull(SidebarService.peekInstance());
    }

    @Test
    public void filmBufferEntryExplainsTheSetting() {
        SettingsIndex index = SettingsIndexWalker.walk(mContext);
        boolean found = false;

        for (SettingsIndex.Entry entry : index.getEntries()) {
            if (entry.title.equals(mContext.getString(R.string.utubot_films_buffer))) {
                assertEquals(mContext.getString(R.string.utubot_films_buffer_desc), entry.help);
                found = true;
            }
        }

        assertTrue("No Film buffer entry in the index", found);
    }

    @Test
    public void searchHistoryIsClearedOnlyOutsideTheWalk() {
        assertFalse(SearchSettingsPresenter.shouldClearSearchHistory(true, true));
        assertTrue(SearchSettingsPresenter.shouldClearSearchHistory(false, true));
        assertFalse(SearchSettingsPresenter.shouldClearSearchHistory(false, false));
    }

    @Test
    public void homeRowsAreUpdatedOnlyOutsideTheWalk() {
        assertFalse(MainUISettingsPresenter.shouldUpdateHomeRows(true));
        assertTrue(MainUISettingsPresenter.shouldUpdateHomeRows(false));
    }

    @Test
    public void nameOfKeepsOnlyTheNameBeforeTheValue() {
        assertEquals("Restore app data", SettingsIndexWalker.nameOf("Restore app data:\n/data/user/0/app/cache"));
        assertEquals("Browse refresh", SettingsIndexWalker.nameOf("Browse refresh"));
        assertEquals("Up to date", SettingsIndexWalker.nameOf("Up to date (" + SettingsIndexWalker.VERSION_NAME + ")"));
        assertEquals("LeanbackAssistant", SettingsIndexWalker.nameOf("LeanbackAssistant " + SettingsIndexWalker.VERSION_NAME));
    }

    private static int countUnder(SettingsIndex index, String section) {
        int count = 0;
        for (SettingsIndex.Entry entry : index.getEntries()) {
            if (entry.path.startsWith(section)) {
                count++;
            }
        }

        return count;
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
