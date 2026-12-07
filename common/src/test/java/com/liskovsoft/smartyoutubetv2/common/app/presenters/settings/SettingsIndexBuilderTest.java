package com.liskovsoft.smartyoutubetv2.common.app.presenters.settings;

import android.content.Context;

import com.liskovsoft.mediaserviceinterfaces.oauth.Account;
import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.SettingsItem;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.OptionCategory;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.OptionItem;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.AppDialogPresenter;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.SettingsCardsPresenter;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.service.SidebarService;
import com.liskovsoft.smartyoutubetv2.common.misc.AppDataSourceManager;
import com.liskovsoft.smartyoutubetv2.common.prefs.SearchData;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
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
    private static final Map<String, Integer> SECTION_FLOORS = new HashMap<>();
    static {
        SECTION_FLOORS.put("Player", 637);
        SECTION_FLOORS.put("System", 92);
        SECTION_FLOORS.put("User interface", 224);
        SECTION_FLOORS.put("Content Filtering", 80);
        SECTION_FLOORS.put("Search", 11);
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
     * With the search history off the walk must not clear it: the Search card's finish callback is not run in record mode
     */
    @Test
    public void walkWithSearchHistoryDisabledKeepsTheSearchSettings() {
        SearchData searchData = SearchData.instance(mContext);
        searchData.setSearchHistoryDisabled(true);
        try {
            SettingsIndex index = SettingsIndexBuilder.build(mContext);

            assertTrue(countUnder(index, mContext.getString(R.string.settings_search)) > 0);
            assertTrue(searchData.isSearchHistoryDisabled());
            assertFalse(AppDialogPresenter.instance(mContext).isRecording());
        } finally {
            searchData.setSearchHistoryDisabled(false);
        }
    }

    /**
     * The walk's dialogs are recorded, not shown: a dialog a second thread shows meanwhile is not in the index
     */
    @Test
    public void dialogFromAnotherThreadDuringTheWalkIsNotRecorded() throws InterruptedException {
        final String otherDialog = "Shown from another thread";
        final Thread[] other = new Thread[1];
        final List<Throwable> errors = Collections.synchronizedList(new ArrayList<>());
        final boolean[] cardsWalked = {false};
        SettingsCardsPresenter.Cards otherCards = new SettingsCardsPresenter.Cards() {
            @Override
            public String getTitle(Context context) {
                return "Shown from another thread";
            }

            @Override
            public List<SettingsItem> getItems(Context context) {
                cardsWalked[0] = true;
                return Collections.emptyList();
            }
        };

        SettingsIndex index = SettingsIndexBuilder.build(mContext, new SettingsIndexBuilder.Listener() {
            @Override
            public void onOption(String dialogTitle, String rowTitle) {
                if (other[0] == null) {
                    other[0] = new Thread(() -> {
                        try {
                            AppDialogPresenter.instance(mContext).showDialog(otherDialog);
                            SettingsCardsPresenter.instance(mContext).show(otherCards);
                        } catch (Throwable e) {
                            errors.add(e);
                        }
                    });
                    other[0].start();
                    try {
                        other[0].join();
                    } catch (InterruptedException e) {
                        throw new RuntimeException(e);
                    }
                }
            }

            @Override
            public void onFailure(String rowTitle, RuntimeException error) {
            }
        });

        assertNotNull(other[0]);
        assertEquals(0, countDialog(index, otherDialog));
        assertFalse(cardsWalked[0]);
        assertFalse(AppDialogPresenter.instance(mContext).isRecording());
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

    /**
     * The Accounts walk runs with accounts present: its dialog is recorded without the avatars, and nothing fails
     */
    @Test
    public void accountsWalkIsIndexedWithoutFailure() {
        List<String> failures = new ArrayList<>();
        SettingsIndex index = SettingsIndexBuilder.build(mContext, new SettingsIndexBuilder.Listener() {
            @Override
            public void onOption(String dialogTitle, String rowTitle) {
            }

            @Override
            public void onFailure(String rowTitle, RuntimeException error) {
                failures.add(rowTitle + ": " + error);
            }
        });

        assertTrue("Presenters failed: " + failures, failures.isEmpty());
        assertTrue(countUnder(index, mContext.getString(R.string.settings_accounts)) > 0);
    }

    @Test
    public void accountsDialogIsRecordedWithoutAvatarsWhileWalking() {
        AppDialogPresenter dialogs = AppDialogPresenter.instance(mContext);
        List<String> titles = new ArrayList<>();
        List<String> rows = new ArrayList<>();
        int[] avatarRequests = {0};
        dialogs.setRecorder((title, categories, nested, prefix) -> {
            titles.add(title != null ? title.toString() : "");
            for (OptionCategory category : categories) {
                for (OptionItem option : category.options) {
                    if (option.getTitle() != null) {
                        rows.add(option.getTitle().toString());
                    }
                }
            }
        });
        try {
            AccountSettingsPresenter.instance(mContext).showAccounts(Arrays.asList(
                    new StubAccount("Alice", "alice@example.com", avatarRequests),
                    new StubAccount("Bob", "bob@example.com", avatarRequests)));
        } finally {
            dialogs.setRecorder(null);
        }

        assertEquals(1, titles.size());
        assertEquals(0, avatarRequests[0]);
        assertTrue(rows.toString(), rows.stream().anyMatch(row -> row.contains("Alice")));
        assertTrue(rows.toString(), rows.stream().anyMatch(row -> row.contains("Bob")));
    }

    private static final class StubAccount implements Account {
        private final String mName;
        private final String mEmail;
        private final int[] mAvatarRequests;

        StubAccount(String name, String email, int[] avatarRequests) {
            mName = name;
            mEmail = email;
            mAvatarRequests = avatarRequests;
        }

        @Override public int getId() { return 0; }
        @Override public String getName() { return mName; }
        @Override public String getEmail() { return mEmail; }
        @Override public String getAvatarImageUrl() { mAvatarRequests[0]++; return null; }
        @Override public boolean isSelected() { return false; }
        @Override public boolean isEmpty() { return false; }
        @Override public String getProfileName() { return mName; }
        @Override public String getSharedProfileName() { return null; }
        @Override public boolean hasChannel() { return true; }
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

    private static int countDialog(SettingsIndex index, String dialogTitle) {
        int count = 0;
        for (SettingsIndex.Entry entry : index.getEntries()) {
            if (entry.dialogTitle.equals(dialogTitle)) {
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
