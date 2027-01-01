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

import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import java.util.ArrayList;
import java.util.Arrays;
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

    /**
     * The walk records only from the thread that set the recorder: a dialog or a card a second thread shows meanwhile
     * reaches neither the recorder nor the index
     */
    @Test
    public void dialogAndCardsFromAnotherThreadDuringTheWalkAreNotRecorded() throws InterruptedException {
        AppDialogPresenter dialogs = AppDialogPresenter.instance(mContext);
        SettingsCardsPresenter cards = SettingsCardsPresenter.instance(mContext);
        List<String> dialogTitles = Collections.synchronizedList(new ArrayList<>());
        boolean[] cardsWalked = {false};
        dialogs.setRecorder((title, categories, nested, prefix) ->
                dialogTitles.add(title != null ? title.toString() : ""));
        cards.setRecorder(section -> {
            cardsWalked[0] = true;
            section.getItems(mContext);
        });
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
        Thread other = new Thread(() -> {
            try {
                dialogs.showDialog("Shown from another thread");
                cards.show(otherCards);
            } catch (Throwable ignored) {
            }
        });
        other.start();
        other.join();
        dialogs.setRecorder(null);
        cards.setRecorder(null);

        assertEquals(0, dialogTitles.size());
        assertFalse(cardsWalked[0]);
        assertFalse(dialogs.isRecording());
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
