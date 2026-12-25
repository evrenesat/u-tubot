package com.liskovsoft.smartyoutubetv2.common.prefs;

import android.app.Application;
import android.content.Context;

import com.liskovsoft.mediaserviceinterfaces.oauth.Account;
import com.liskovsoft.sharedutils.helpers.Helpers;

import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.ConscryptMode;
import org.robolectric.shadows.ShadowLooper;

import static org.junit.Assert.assertSame;

/**
 * Which account opens which search screen (UTB-1323): the skin is the account's (see MainUIData) and the skin is what picks the
 * activity that shows SearchView. The activities live in the tv module, so this asserts the account's skin - the one input - and
 * {@code ModernSkinTest} asserts that each skin resolves SearchView to its screen.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28, application = Application.class)
@ConscryptMode(ConscryptMode.Mode.OFF)
public class SearchScreenPerAccountTest {
    private static final String DATA_KEY = "main_ui_data2";
    private static final Account OWNER = TestAccounts.named("Owner");
    private static final Account DAUGHTER = TestAccounts.named("Daughter");

    @Before
    public void setUp() {
        AppPrefs prefs = prefs();
        prefs.onAccountChanged(null);
        prefs.resetSharedSettingsProfileForTesting();
        prefs.setData(DATA_KEY, "");
        prefs.setData("anonymous_" + DATA_KEY, "");
        clear(OWNER);
        clear(DAUGHTER);
        MainUIData.resetInstanceForTesting();
    }

    @After
    public void tearDown() {
        AppPrefs prefs = prefs();
        prefs.onAccountChanged(null);
        MainUIData.instance(getContext()).setSkinId(MainUIData.SKIN_CLASSIC);
        ShadowLooper.shadowMainLooper().idle();
        MainUIData.resetInstanceForTesting();
        prefs.setData(DATA_KEY, "");
        prefs.setData("anonymous_" + DATA_KEY, "");
        clear(OWNER);
        clear(DAUGHTER);
    }

    /**
     * The account with settings of its own and the one added later open the same screens, the search one included (UTB-1323)
     */
    @Test
    public void everyAccountOpensTheSameSearchScreen() {
        assertSkinOf(OWNER, MainUIData.SKIN_HYBRID);
        assertSkinOf(DAUGHTER, MainUIData.SKIN_HYBRID);
    }

    /**
     * An account whose settings were saved before the skins existed carries no skin: it opens the screens of new users
     */
    @Test
    public void anAccountWithSettingsFromBeforeTheSkinsOpensTheSameScreens() {
        prefs().onAccountChanged(DAUGHTER);
        prefs().setProfileData(DATA_KEY, beforeTheSkins());
        MainUIData.resetInstanceForTesting();

        assertSkinOf(DAUGHTER, MainUIData.SKIN_HYBRID);
    }

    /**
     * The look an account picked itself is kept: only an account that never picked one moves
     */
    @Test
    public void anAccountThatPickedTheClassicSkinKeepsItsOwn() {
        prefs().onAccountChanged(OWNER);
        MainUIData.instance(getContext()).setSkinId(MainUIData.SKIN_CLASSIC);
        ShadowLooper.shadowMainLooper().idle();

        assertSkinOf(OWNER, MainUIData.SKIN_CLASSIC);
    }

    private static void assertSkinOf(Account account, int expected) {
        prefs().onAccountChanged(account);
        MainUIData.resetInstanceForTesting();

        assertSame("the skin of " + account.getName(), expected, MainUIData.instance(getContext()).getSkinId());
    }

    /**
     * Saved like MainUIData did before the skin and the hide-unused-sidebar setting: the menus, and no skin slot
     */
    private static String beforeTheSkins() {
        Object[] data = new Object[31];
        data[12] = MainUIData.MENU_ITEM_DEFAULT;
        return Helpers.mergeData(data);
    }

    private static void clear(Account account) {
        prefs().setData(account.getProfileName() + "_" + DATA_KEY, "");
    }

    private static AppPrefs prefs() {
        return AppPrefs.instance(getContext());
    }

    private static Context getContext() {
        return RuntimeEnvironment.getApplication();
    }
}