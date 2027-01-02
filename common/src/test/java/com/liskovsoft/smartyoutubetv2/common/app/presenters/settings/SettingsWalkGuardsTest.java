package com.liskovsoft.smartyoutubetv2.common.app.presenters.settings;

import android.content.Context;

import com.liskovsoft.mediaserviceinterfaces.ContentService;
import com.liskovsoft.mediaserviceinterfaces.oauth.Account;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.SettingsItem;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.AppDialogPresenter;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.BrowsePresenter;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.SettingsCardsPresenter;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.service.SidebarService;
import com.liskovsoft.smartyoutubetv2.common.misc.MediaServiceManager;
import com.liskovsoft.smartyoutubetv2.common.prefs.SearchData;

import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;
import org.robolectric.shadows.ShadowLooper;
import org.robolectric.util.ReflectionHelpers;

import java.lang.reflect.Proxy;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.concurrent.CountDownLatch;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class SettingsWalkGuardsTest {
    private Context mContext;
    private SettingsIndexWalker.Snapshot mState;
    private Object mOriginalContentService;
    private final List<String> mDialogs = new ArrayList<>();
    private final CountDownLatch mClearedHistory = new CountDownLatch(1);

    @Before
    public void setUp() {
        mContext = RuntimeEnvironment.getApplication();
        mState = SettingsIndexWalker.resetState(mContext);
        mOriginalContentService = ReflectionHelpers.getField(MediaServiceManager.instance(), "mContentService");
        ReflectionHelpers.setField(MediaServiceManager.instance(), "mContentService", contentService());
    }

    @After
    public void tearDown() {
        ReflectionHelpers.setField(MediaServiceManager.instance(), "mContentService", mOriginalContentService);
        BrowsePresenter.unhold();
        SidebarService.discardInstance();
        AppDialogPresenter.instance(mContext).setRecorder(null);
        SettingsCardsPresenter.instance(mContext).setRecorder(null);
        mState.restore();
    }

    /**
     * The walk records the accounts' dialog at once: it doesn't wait for the avatars to load and never looks them up
     */
    @Test
    public void walkBuildsTheAccountsDialogWithoutWaitingForAvatars() {
        AppDialogPresenter.instance(mContext).setRecorder((title, categories, nested, prefix) -> mDialogs.add(String.valueOf(title)));
        SettingsCardsPresenter.instance(mContext).setRecorder(cards -> {});
        int[] avatarRequests = {0};
        List<Account> accounts = Collections.singletonList(account("Name", "https://avatar.example.invalid/a.png", avatarRequests));

        AccountSettingsPresenter.instance(mContext).showAccounts(accounts);

        assertEquals(1, mDialogs.size());
        assertEquals(0, avatarRequests[0]);
    }

    /**
     * Outside the walk the accounts' dialog looks up the avatar of every account
     */
    @Test
    public void accountsDialogRequestsAvatarsOutsideTheWalk() {
        AppDialogPresenter.instance(mContext).setRecorder(null);
        int[] avatarRequests = {0};
        List<Account> accounts = Collections.singletonList(account("Name", null, avatarRequests));

        AccountSettingsPresenter.instance(mContext).showAccounts(accounts);

        assertEquals(1, avatarRequests[0]);
    }

    /**
     * The walk never clears the search history, even with the history disabled
     */
    @Test
    public void walkDoesNotClearTheSearchHistory() throws InterruptedException {
        SearchData searchData = SearchData.instance(mContext);
        searchData.setSearchHistoryDisabled(true);
        AppDialogPresenter.instance(mContext).setRecorder((title, categories, nested, prefix) -> {});
        try {
            SearchSettingsPresenter.instance(mContext).showGeneral();

            assertFalse(awaitHistoryCleared(500));
        } finally {
            searchData.setSearchHistoryDisabled(false);
        }
    }

    /**
     * Outside the walk, with the history disabled, the history is cleared when the General card closes
     */
    @Test
    public void searchHistoryIsClearedWhenTheGeneralCardClosesOutsideTheWalk() throws InterruptedException {
        SearchData searchData = SearchData.instance(mContext);
        searchData.setSearchHistoryDisabled(true);
        AppDialogPresenter.instance(mContext).setRecorder(null);
        try {
            SearchSettingsPresenter.instance(mContext).showGeneral();
            AppDialogPresenter.instance(mContext).onFinish();

            assertTrue(awaitHistoryCleared(2000));
        } finally {
            searchData.setSearchHistoryDisabled(false);
        }
    }

    /**
     * The walk updates Home rows only from the dialog's finish callback outside the walk: nothing is loaded while recording
     */
    @Test
    public void homeRowsAreUpdatedOnlyOutsideTheWalkAtTheCallSite() {
        BrowsePresenter.unhold();
        AppDialogPresenter dialogs = AppDialogPresenter.instance(mContext);
        dialogs.setRecorder((title, categories, nested, prefix) -> {});

        MainUISettingsPresenter.instance(mContext).showHome();

        assertNull(ReflectionHelpers.getStaticField(BrowsePresenter.class, "sInstance"));

        dialogs.setRecorder(null);
        MainUISettingsPresenter.instance(mContext).showHome();
        dialogs.onFinish();

        assertNotNull(ReflectionHelpers.getStaticField(BrowsePresenter.class, "sInstance"));
    }

    /**
     * The walk records only from the thread that set the recorder: a dialog or a card a second thread shows meanwhile
     * reaches neither the recorder nor the index
     */
    @Test
    public void dialogAndCardsFromAnotherThreadAreNotRecorded() throws InterruptedException {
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

    private boolean awaitHistoryCleared(long timeoutMs) {
        long deadline = System.currentTimeMillis() + timeoutMs;
        while (System.currentTimeMillis() < deadline) {
            ShadowLooper.idleMainLooper();
            if (mClearedHistory.getCount() == 0) {
                return true;
            }
            try {
                Thread.sleep(20);
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
                return false;
            }
        }
        ShadowLooper.idleMainLooper();
        return mClearedHistory.getCount() == 0;
    }

    private ContentService contentService() {
        return (ContentService) Proxy.newProxyInstance(ContentService.class.getClassLoader(), new Class<?>[]{ContentService.class},
                (proxy, method, args) -> {
                    if (method.getName().equals("clearSearchHistory")) {
                        mClearedHistory.countDown();
                    }
                    return null;
                });
    }

    private static Account account(String name, String avatarUrl, int[] avatarRequests) {
        return (Account) Proxy.newProxyInstance(Account.class.getClassLoader(), new Class<?>[]{Account.class}, (proxy, method, args) -> {
            switch (method.getName()) {
                case "getName":
                    return name;
                case "getAvatarImageUrl":
                    avatarRequests[0]++;
                    return avatarUrl;
                case "isSelected":
                case "hasChannel":
                    return false;
                case "isEmpty":
                    return false;
                case "hashCode":
                    return name.hashCode();
                case "equals":
                    return proxy == args[0];
                case "toString":
                    return name;
                default:
                    return null;
            }
        });
    }
}
