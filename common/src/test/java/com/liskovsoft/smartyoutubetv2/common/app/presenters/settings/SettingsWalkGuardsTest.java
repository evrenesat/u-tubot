package com.liskovsoft.smartyoutubetv2.common.app.presenters.settings;

import android.content.Context;

import com.liskovsoft.mediaserviceinterfaces.ContentService;
import com.liskovsoft.mediaserviceinterfaces.oauth.Account;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.AppDialogPresenter;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.SettingsCardsPresenter;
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
        AppDialogPresenter.instance(mContext).setRecorder(null);
        SettingsCardsPresenter.instance(mContext).setRecorder(null);
        mState.restore();
    }

    /**
     * The walk records the accounts' dialog at once: it doesn't wait for the avatars to load
     */
    @Test
    public void walkBuildsTheAccountsDialogWithoutWaitingForAvatars() {
        AppDialogPresenter.instance(mContext).setRecorder((title, categories, nested, prefix) -> mDialogs.add(String.valueOf(title)));
        SettingsCardsPresenter.instance(mContext).setRecorder(cards -> {});
        List<Account> accounts = Collections.singletonList(account("Name", "https://avatar.example.invalid/a.png"));

        AccountSettingsPresenter.instance(mContext).showAccounts(accounts);

        assertEquals(1, mDialogs.size());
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

    private static Account account(String name, String avatarUrl) {
        return (Account) Proxy.newProxyInstance(Account.class.getClassLoader(), new Class<?>[]{Account.class}, (proxy, method, args) -> {
            switch (method.getName()) {
                case "getName":
                    return name;
                case "getAvatarImageUrl":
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
