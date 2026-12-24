package com.liskovsoft.smartyoutubetv2.common.prefs;

import android.content.Context;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;

import com.liskovsoft.mediaserviceinterfaces.oauth.Account;
import com.liskovsoft.sharedutils.helpers.Helpers;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.dialogs.menu.providers.ContextMenuManager;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.dialogs.menu.providers.ContextMenuProvider;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.dialogs.menu.providers.channelgroup.ChannelGroupMenuProvider;
import com.liskovsoft.smartyoutubetv2.common.prefs.MainUIData.ColorScheme;
import com.liskovsoft.smartyoutubetv2.common.utils.Utils;

import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.Shadows;
import org.robolectric.annotation.Config;
import org.robolectric.shadows.ShadowLooper;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class MainUIDataTest {
    private static final String DATA_KEY = "main_ui_data2";
    private static final Account FIRST_ACCOUNT = TestAccounts.FIRST;
    private static final Account SECOND_ACCOUNT = TestAccounts.SECOND;
    private static final int[] CARD_MENUS = {MainUIData.MENU_VIDEOS, MainUIData.MENU_SUBSCRIPTIONS, MainUIData.MENU_HISTORY,
            MainUIData.MENU_PLAYLISTS};

    /**
     * The app updated since its install (the test package is a first install by default)
     */
    private static void setUpdated() {
        Context context = RuntimeEnvironment.getApplication();
        try {
            PackageInfo info = context.getPackageManager().getPackageInfo(context.getPackageName(), 0);
            info.firstInstallTime = 1_000;
            info.lastUpdateTime = 2_000;
            Shadows.shadowOf(context.getPackageManager()).installPackage(info);
        } catch (PackageManager.NameNotFoundException e) {
            throw new AssertionError(e);
        }
    }

    @Before
    public void setUp() {
        getPrefs().onAccountChanged(null); // the anonymous account
        getPrefs().resetSharedSettingsProfileForTesting();
        clearSaved();
    }

    @After
    public void tearDown() {
        Utils.sHandler.removeCallbacksAndMessages(null);
        getPrefs().onAccountChanged(null);
        getPrefs().resetSharedSettingsProfileForTesting();
        clearSaved();
    }

    /**
     * The shared settings are the first account's (e.g. from before each account had its own): an added account doesn't get them
     */
    @Test
    public void addedAccountStartsFromTheDefaultColorScheme() {
        AppPrefs prefs = getPrefs();
        MainUIData data = getData();
        int defaultId = data.getColorScheme().id;

        prefs.setData(DATA_KEY, sharedSettings(getOtherScheme(data, defaultId)));
        prefs.onAccountChanged(SECOND_ACCOUNT);

        assertEquals(defaultId, data.getColorScheme().id);
    }

    /**
     * SmartTube's backup or a version before this one: the shared settings are the account's they were made with
     */
    @Test
    public void accountTheSharedSettingsWereMadeWithKeepsThem() {
        AppPrefs prefs = getPrefs();
        MainUIData data = getData();
        int defaultId = data.getColorScheme().id;
        ColorScheme picked = getOtherScheme(data, defaultId);

        prefs.setData(DATA_KEY, sharedSettings(picked));
        prefs.onAccountChanged(FIRST_ACCOUNT);
        prefs.initSharedSettingsProfile(); // the app starts with these settings
        prefs.onAccountChanged(FIRST_ACCOUNT);

        assertEquals(picked.id, data.getColorScheme().id);

        prefs.onAccountChanged(SECOND_ACCOUNT);

        assertEquals(defaultId, data.getColorScheme().id);

        // Copied to the account's own: a later change of the shared ones doesn't reach it
        prefs.setData(DATA_KEY, sharedSettings(getOtherScheme(data, defaultId, picked.id)));
        prefs.onAccountChanged(FIRST_ACCOUNT);

        assertEquals(picked.id, data.getColorScheme().id);
    }

    /**
     * "Use separate settings per each account" was off: every account used the shared settings, and keeps them
     */
    @Test
    public void sharedSettingsInUseStayWithEachAccount() {
        AppPrefs prefs = getPrefs();
        MainUIData data = getData();
        int defaultId = data.getColorScheme().id;
        ColorScheme picked = getOtherScheme(data, defaultId);
        String stale = sharedSettings(getOtherScheme(data, defaultId, picked.id));

        prefs.setData(DATA_KEY, sharedSettings(picked));
        prefs.setData(FIRST_ACCOUNT.getName() + "_" + DATA_KEY, stale); // from before the switch was turned off
        prefs.setData(SECOND_ACCOUNT.getName() + "_" + DATA_KEY, stale);
        prefs.putBoolean("multi_profiles", false);

        prefs.migrateSharedSettings(); // the app starts with these settings

        prefs.onAccountChanged(FIRST_ACCOUNT);

        assertEquals(picked.id, data.getColorScheme().id);

        prefs.onAccountChanged(SECOND_ACCOUNT);

        assertEquals(picked.id, data.getColorScheme().id);
    }

    @Test
    public void eachAccountHasItsOwnColorScheme() {
        AppPrefs prefs = getPrefs();
        MainUIData data = getData();
        int defaultId = data.getColorScheme().id;
        ColorScheme picked = getOtherScheme(data, defaultId);

        prefs.onAccountChanged(FIRST_ACCOUNT);
        data.setColorScheme(picked);
        ShadowLooper.shadowMainLooper().idle();

        prefs.onAccountChanged(SECOND_ACCOUNT);

        assertEquals(defaultId, data.getColorScheme().id);

        prefs.onAccountChanged(FIRST_ACCOUNT);

        assertEquals(picked.id, data.getColorScheme().id);
    }

    /**
     * New users (a first install, no settings saved) get the hybrid skin, saved at once: an update keeps it
     */
    @Test
    public void newUsersGetTheHybridSkin() {
        assertEquals(MainUIData.SKIN_HYBRID, getData().getSkinId());

        ShadowLooper.shadowMainLooper().idle();
        setUpdated();
        MainUIData.resetInstanceForTesting();

        assertEquals(MainUIData.SKIN_HYBRID, getData().getSkinId());
    }

    /**
     * An updated install whose account never saved settings (all defaults) gets the skin of new users: every account
     * opens the same screens, the search one included (UTB-1323)
     */
    @Test
    public void updatedInstallWithoutSettingsGetsTheNewUserSkin() {
        setUpdated();
        MainUIData.resetInstanceForTesting();

        assertEquals(MainUIData.SKIN_HYBRID, getData().getSkinId());

        ShadowLooper.shadowMainLooper().idle();
        MainUIData.resetInstanceForTesting();

        assertEquals(MainUIData.SKIN_HYBRID, getData().getSkinId());
    }

    /**
     * The daughter's case (UTB-1323): an account added after an update that never saved settings opens the same screens
     * as the account that has them, the search one included; the saved pick of the first account is kept
     */
    @Test
    public void anAccountAddedAfterAnUpdateGetsTheNewUserSkin() {
        AppPrefs prefs = getPrefs();
        MainUIData data = getData();
        setUpdated();
        MainUIData.resetInstanceForTesting();

        prefs.onAccountChanged(FIRST_ACCOUNT);
        data.setSkinId(MainUIData.SKIN_MODERN);
        ShadowLooper.shadowMainLooper().idle();

        prefs.onAccountChanged(SECOND_ACCOUNT);

        assertEquals(MainUIData.SKIN_HYBRID, data.getSkinId());

        prefs.onAccountChanged(FIRST_ACCOUNT);

        assertEquals(MainUIData.SKIN_MODERN, data.getSkinId());
    }

    /**
     * Saved before there were skins: no skin was ever picked, so the account gets the skin of new users and its saved
     * values are kept (UTB-1323)
     */
    @Test
    public void settingsSavedBeforeSkinsGetTheNewUserSkin() {
        getPrefs().setProfileData(DATA_KEY, oldMenuSettings(MainUIData.MENU_ITEM_DEFAULT, new ArrayList<>()));
        MainUIData.resetInstanceForTesting();

        assertEquals(MainUIData.SKIN_HYBRID, getData().getSkinId());

        ShadowLooper.shadowMainLooper().idle();
        MainUIData.resetInstanceForTesting();

        assertEquals(MainUIData.SKIN_HYBRID, getData().getSkinId());
    }

    /**
     * The skin is the slot before the hide-unused-sidebar one, and the two are read apart: a saved sidebar value is not the skin
     * (UTB-1323)
     */
    @Test
    public void theSidebarSettingIsNotReadAsTheSkin() {
        Object[] data = new Object[34];
        data[32] = MainUIData.SKIN_MODERN;
        data[33] = 30;
        getPrefs().setProfileData(DATA_KEY, Helpers.mergeData(data));
        MainUIData.resetInstanceForTesting();

        assertEquals(MainUIData.SKIN_MODERN, getData().getSkinId());
        assertEquals(30, getData().getSidebarHideAfterDays());
    }

    /**
     * A blob that ends at the skin slot keeps the skin it saved: the two slots are not both required
     */
    @Test
    public void aBlobEndingAtTheSkinSlotKeepsIt() {
        Object[] data = new Object[33];
        data[32] = MainUIData.SKIN_MODERN;
        getPrefs().setProfileData(DATA_KEY, Helpers.mergeData(data));
        MainUIData.resetInstanceForTesting();

        assertEquals(MainUIData.SKIN_MODERN, getData().getSkinId());
    }

    /**
     * The slot is there but its value cannot be read: the account did store something, so the old default stays and nothing
     * throws (UTB-1323)
     */
    @Test
    public void aSkinSlotThatCannotBeReadKeepsTheClassicDefault() {
        Object[] data = new Object[33];
        data[32] = "not-a-number";
        getPrefs().setProfileData(DATA_KEY, Helpers.mergeData(data));
        MainUIData.resetInstanceForTesting();

        assertEquals(MainUIData.SKIN_CLASSIC, getData().getSkinId());
    }

    @Test
    public void skinPickedIsKept() {
        getData().setSkinId(MainUIData.SKIN_MODERN);
        ShadowLooper.shadowMainLooper().idle();
        MainUIData.resetInstanceForTesting();

        assertEquals(MainUIData.SKIN_MODERN, getData().getSkinId());
    }

    /**
     * Saved after the context menus (slots 25 - 31): they're kept along with it
     */
    @Test
    public void skinPickedKeepsTheMenus() {
        getData().setMenuItemDisabled(MainUIData.MENU_VIDEOS, MainUIData.MENU_ITEM_MARK_AS_WATCHED);
        getData().setSkinId(MainUIData.SKIN_MODERN);
        ShadowLooper.shadowMainLooper().idle();
        MainUIData.resetInstanceForTesting();

        assertEquals(MainUIData.SKIN_MODERN, getData().getSkinId());
        assertFalse(getData().isMenuItemEnabled(MainUIData.MENU_VIDEOS, MainUIData.MENU_ITEM_MARK_AS_WATCHED));
    }

    @Test
    public void eachAccountHasItsOwnSkin() {
        AppPrefs prefs = getPrefs();
        MainUIData data = getData();

        prefs.onAccountChanged(FIRST_ACCOUNT);
        data.setSkinId(MainUIData.SKIN_MODERN);
        ShadowLooper.shadowMainLooper().idle();

        prefs.onAccountChanged(SECOND_ACCOUNT);

        // A new account: the skin of new users
        assertEquals(MainUIData.SKIN_HYBRID, data.getSkinId());

        prefs.onAccountChanged(FIRST_ACCOUNT);

        assertEquals(MainUIData.SKIN_MODERN, data.getSkinId());
    }

    /**
     * The skin of the signed-out account is its own too: an account added under it still opens the new users' screens (UTB-1323)
     */
    @Test
    public void aSkinPickedWhileSignedOutIsNotTheAccountsOwn() {
        AppPrefs prefs = getPrefs();
        MainUIData data = getData();

        data.setSkinId(MainUIData.SKIN_CLASSIC);
        ShadowLooper.shadowMainLooper().idle();

        prefs.onAccountChanged(FIRST_ACCOUNT);

        assertEquals(MainUIData.SKIN_HYBRID, data.getSkinId());
    }

    /**
     * The daughter's case on the screen (UTB-1323): an account whose settings were saved before the skins existed opens the
     * screens of new users, the search one included, while the account that picked a skin keeps it
     */
    @Test
    public void anAccountWithSettingsFromBeforeTheSkinsOpensTheSameScreens() {
        AppPrefs prefs = getPrefs();
        MainUIData data = getData();

        prefs.onAccountChanged(FIRST_ACCOUNT);
        data.setSkinId(MainUIData.SKIN_CLASSIC);
        ShadowLooper.shadowMainLooper().idle();

        prefs.onAccountChanged(SECOND_ACCOUNT);
        getPrefs().setProfileData(DATA_KEY, oldMenuSettings(MainUIData.MENU_ITEM_DEFAULT, new ArrayList<>()));
        MainUIData.resetInstanceForTesting();

        assertEquals(MainUIData.SKIN_HYBRID, getData().getSkinId());

        prefs.onAccountChanged(FIRST_ACCOUNT);

        assertEquals("the pick of the account that made it is kept", MainUIData.SKIN_CLASSIC, getData().getSkinId());
    }

    @Test
    public void copiedSettingsReplaceTheAccountsOwn() {
        AppPrefs prefs = getPrefs();
        MainUIData data = getData();
        int defaultId = data.getColorScheme().id;
        ColorScheme picked = getOtherScheme(data, defaultId);
        ColorScheme other = getOtherScheme(data, defaultId, picked.id);

        prefs.onAccountChanged(FIRST_ACCOUNT);
        data.setColorScheme(picked);
        ShadowLooper.shadowMainLooper().idle();
        prefs.onAccountChanged(SECOND_ACCOUNT);
        data.setColorScheme(other); // not saved yet

        prefs.copyProfileData(FIRST_ACCOUNT);
        ShadowLooper.shadowMainLooper().idle();

        assertEquals(picked.id, data.getColorScheme().id);

        prefs.onAccountChanged(FIRST_ACCOUNT);

        assertEquals(picked.id, data.getColorScheme().id);

        prefs.onAccountChanged(SECOND_ACCOUNT); // saved too

        assertEquals(picked.id, data.getColorScheme().id);
    }

    @Test
    public void copiedFromAccountWithoutItsOwnGivesTheDefaults() {
        AppPrefs prefs = getPrefs();
        MainUIData data = getData();
        int defaultId = data.getColorScheme().id;

        prefs.onAccountChanged(SECOND_ACCOUNT);
        data.setColorScheme(getOtherScheme(data, defaultId));
        ShadowLooper.shadowMainLooper().idle();

        prefs.copyProfileData(FIRST_ACCOUNT);

        assertEquals(defaultId, data.getColorScheme().id);
    }

    @Test
    public void copiedFromTheAccountTheSharedSettingsWereMadeWith() {
        AppPrefs prefs = getPrefs();
        MainUIData data = getData();
        ColorScheme picked = getOtherScheme(data, data.getColorScheme().id);

        prefs.setData(DATA_KEY, sharedSettings(picked));
        prefs.onAccountChanged(FIRST_ACCOUNT);
        prefs.initSharedSettingsProfile(); // the app starts with these settings

        // The first account never read its settings since: none of them copied to its own yet
        prefs.onAccountChanged(SECOND_ACCOUNT);
        prefs.copyProfileData(FIRST_ACCOUNT);

        assertEquals(picked.id, data.getColorScheme().id);
    }

    /**
     * Its settings are all the copied ones: none of the shared ones come back
     */
    @Test
    public void copiedIntoTheAccountTheSharedSettingsWereMadeWith() {
        AppPrefs prefs = getPrefs();
        MainUIData data = getData();
        int defaultId = data.getColorScheme().id;
        ColorScheme picked = getOtherScheme(data, defaultId);

        prefs.setData(DATA_KEY, sharedSettings(picked));
        prefs.onAccountChanged(SECOND_ACCOUNT);
        prefs.initSharedSettingsProfile(); // the app starts with these settings
        prefs.onAccountChanged(SECOND_ACCOUNT);

        assertEquals(picked.id, data.getColorScheme().id);

        prefs.copyProfileData(FIRST_ACCOUNT);

        assertEquals(defaultId, data.getColorScheme().id);
    }

    @Test
    public void shareQrLinkIsInTheMenuByDefault() {
        assertTrue(getData().isMenuItemEnabled(MainUIData.MENU_VIDEOS, MainUIData.MENU_ITEM_SHARE_QR_LINK));
    }

    /**
     * It was in the menu settings before it was on by default: one turned off stays off
     */
    @Test
    public void shareQrLinkTurnedOffStaysOff() {
        getData().setMenuItemDisabled(MainUIData.MENU_VIDEOS, MainUIData.MENU_ITEM_SHARE_QR_LINK);
        ShadowLooper.shadowMainLooper().idle();
        MainUIData.resetInstanceForTesting();

        assertFalse(getData().isMenuItemEnabled(MainUIData.MENU_VIDEOS, MainUIData.MENU_ITEM_SHARE_QR_LINK));
    }

    @Test
    public void markAsWatchedIsInTheMenuByDefault() {
        assertTrue(getData().isMenuItemEnabled(MainUIData.MENU_VIDEOS, MainUIData.MENU_ITEM_MARK_AS_WATCHED));
    }

    /**
     * It was in the menu settings before it was on by default: one turned off stays off
     */
    @Test
    public void markAsWatchedTurnedOffStaysOff() {
        getData().setMenuItemDisabled(MainUIData.MENU_VIDEOS, MainUIData.MENU_ITEM_MARK_AS_WATCHED);
        ShadowLooper.shadowMainLooper().idle();
        MainUIData.resetInstanceForTesting();

        assertFalse(getData().isMenuItemEnabled(MainUIData.MENU_VIDEOS, MainUIData.MENU_ITEM_MARK_AS_WATCHED));
    }

    @Test
    public void likeIsNotInTheMenuByDefault() {
        assertFalse(getData().isMenuItemEnabled(MainUIData.MENU_VIDEOS, MainUIData.MENU_ITEM_LIKE));
    }

    @Test
    public void likeComesAfterWatchLater() {
        MainUIData data = getData();

        assertEquals(data.getMenuItemIndex(MainUIData.MENU_VIDEOS, MainUIData.MENU_ITEM_ADD_TO_WATCH_LATER) + 1,
                data.getMenuItemIndex(MainUIData.MENU_VIDEOS, MainUIData.MENU_ITEM_LIKE));
    }

    @Test
    public void likeTurnedOnStaysOn() {
        getData().setMenuItemEnabled(MainUIData.MENU_VIDEOS, MainUIData.MENU_ITEM_LIKE);
        ShadowLooper.shadowMainLooper().idle();
        MainUIData.resetInstanceForTesting();

        assertTrue(getData().isMenuItemEnabled(MainUIData.MENU_VIDEOS, MainUIData.MENU_ITEM_LIKE));
    }

    /**
     * In the menu of every card: a channel's hidden videos have none, any other card of it does
     */
    @Test
    public void excludeChannelFromHidingIsInEveryCardMenuByDefault() {
        MainUIData data = getData();

        assertTrue(data.isMenuItemEnabled(MainUIData.MENU_VIDEOS, MainUIData.MENU_ITEM_EXCLUDE_CHANNEL_FROM_HIDING));
        assertTrue(data.isMenuItemEnabled(MainUIData.MENU_SUBSCRIPTIONS, MainUIData.MENU_ITEM_EXCLUDE_CHANNEL_FROM_HIDING));
        assertTrue(data.isMenuItemEnabled(MainUIData.MENU_HISTORY, MainUIData.MENU_ITEM_EXCLUDE_CHANNEL_FROM_HIDING));
        assertTrue(data.isMenuItemEnabled(MainUIData.MENU_PLAYLISTS, MainUIData.MENU_ITEM_EXCLUDE_CHANNEL_FROM_HIDING));
        assertFalse(data.isMenuItemEnabled(MainUIData.MENU_SIDEBAR, MainUIData.MENU_ITEM_EXCLUDE_CHANNEL_FROM_HIDING));
    }

    @Test
    public void excludeChannelFromHidingComesAfterHideKeywords() {
        MainUIData data = getData();

        assertEquals(data.getMenuItemIndex(MainUIData.MENU_VIDEOS, MainUIData.MENU_ITEM_HIDE_KEYWORDS) + 1,
                data.getMenuItemIndex(MainUIData.MENU_VIDEOS, MainUIData.MENU_ITEM_EXCLUDE_CHANNEL_FROM_HIDING));
    }

    @Test
    public void excludeChannelFromHidingTurnedOffStaysOff() {
        getData().setMenuItemDisabled(MainUIData.MENU_VIDEOS, MainUIData.MENU_ITEM_EXCLUDE_CHANNEL_FROM_HIDING);
        ShadowLooper.shadowMainLooper().idle();
        MainUIData.resetInstanceForTesting();

        assertFalse(getData().isMenuItemEnabled(MainUIData.MENU_VIDEOS, MainUIData.MENU_ITEM_EXCLUDE_CHANNEL_FROM_HIDING));
    }

    @Test
    public void subscriptionGroupIsTheItemOfItsProvider() {
        for (ContextMenuProvider provider : new ContextMenuManager(RuntimeEnvironment.getApplication()).getProviders()) {
            if (provider instanceof ChannelGroupMenuProvider) {
                assertEquals(MainUIData.MENU_ITEM_SUBSCRIPTION_GROUP, provider.getId());
                return;
            }
        }

        throw new AssertionError("No ChannelGroupMenuProvider");
    }

    @Test
    public void subscriptionGroupIsAboveTheSidebarOneInEveryCardMenuByDefault() {
        MainUIData data = getData();

        for (int menu : CARD_MENUS) {
            assertTrue("menu " + menu, data.isMenuItemEnabled(menu, MainUIData.MENU_ITEM_SUBSCRIPTION_GROUP));
            assertAboveTheSidebarOne(data, menu);
        }
    }

    /**
     * It was last and off by default: put above the sidebar one and on, wherever that one is
     */
    @Test
    public void subscriptionGroupLastAndOffIsMovedAboveTheSidebarOne() {
        SavedMenus saved = SavedMenus.oldDefaults();
        List<Long> videos = saved.orders.get(MainUIData.MENU_VIDEOS);
        videos.remove((Long) MainUIData.MENU_ITEM_PIN_TO_SIDEBAR);
        videos.add(0, MainUIData.MENU_ITEM_PIN_TO_SIDEBAR);
        saved.save();

        MainUIData data = getData();

        for (int menu : CARD_MENUS) {
            assertTrue("menu " + menu, data.isMenuItemEnabled(menu, MainUIData.MENU_ITEM_SUBSCRIPTION_GROUP));
            assertAboveTheSidebarOne(data, menu);
        }

        assertEquals(0, data.getMenuItemIndex(MainUIData.MENU_VIDEOS, MainUIData.MENU_ITEM_SUBSCRIPTION_GROUP));
    }

    /**
     * Turned on, or moved, it isn't like it was by default: left as it is
     */
    @Test
    public void subscriptionGroupChangedFromItsOldDefaultStaysAsItIs() {
        SavedMenus saved = SavedMenus.oldDefaults();
        saved.items[MainUIData.MENU_VIDEOS] |= MainUIData.MENU_ITEM_SUBSCRIPTION_GROUP;
        List<Long> history = saved.orders.get(MainUIData.MENU_HISTORY);
        history.remove((Long) MainUIData.MENU_ITEM_SUBSCRIPTION_GROUP);
        history.add(0, MainUIData.MENU_ITEM_SUBSCRIPTION_GROUP);
        saved.save();

        MainUIData data = getData();

        assertTrue(data.isMenuItemEnabled(MainUIData.MENU_VIDEOS, MainUIData.MENU_ITEM_SUBSCRIPTION_GROUP));
        assertEquals(data.getMenuItemsOrdered(MainUIData.MENU_VIDEOS).size() - 1,
                data.getMenuItemIndex(MainUIData.MENU_VIDEOS, MainUIData.MENU_ITEM_SUBSCRIPTION_GROUP));
        assertFalse(data.isMenuItemEnabled(MainUIData.MENU_HISTORY, MainUIData.MENU_ITEM_SUBSCRIPTION_GROUP));
        assertEquals(0, data.getMenuItemIndex(MainUIData.MENU_HISTORY, MainUIData.MENU_ITEM_SUBSCRIPTION_GROUP));
        assertTrue(data.isMenuItemEnabled(MainUIData.MENU_SUBSCRIPTIONS, MainUIData.MENU_ITEM_SUBSCRIPTION_GROUP));
        assertAboveTheSidebarOne(data, MainUIData.MENU_SUBSCRIPTIONS);
    }

    /**
     * Once: last and off again after it was moved, it stays like that
     */
    @Test
    public void subscriptionGroupIsMovedOnce() {
        SavedMenus.oldDefaults().save();
        MainUIData data = getData();
        List<Long> order = new ArrayList<>(data.getMenuItemsOrdered(MainUIData.MENU_VIDEOS));
        order.remove((Long) MainUIData.MENU_ITEM_SUBSCRIPTION_GROUP);

        data.setMenuItemDisabled(MainUIData.MENU_VIDEOS, MainUIData.MENU_ITEM_SUBSCRIPTION_GROUP);
        data.setMenuItemsOrder(MainUIData.MENU_VIDEOS, order); // the others first: it comes after them
        ShadowLooper.shadowMainLooper().idle();
        MainUIData.resetInstanceForTesting();

        data = getData();

        assertFalse(data.isMenuItemEnabled(MainUIData.MENU_VIDEOS, MainUIData.MENU_ITEM_SUBSCRIPTION_GROUP));
        assertEquals(data.getMenuItemsOrdered(MainUIData.MENU_VIDEOS).size() - 1,
                data.getMenuItemIndex(MainUIData.MENU_VIDEOS, MainUIData.MENU_ITEM_SUBSCRIPTION_GROUP));
    }

    /**
     * Saved before each menu had its own: last and off there too
     */
    @Test
    public void subscriptionGroupLastAndOffInTheSettingsOfAllMenusIsMoved() {
        List<Long> order = new ArrayList<>();
        for (int menu = 0; menu < MainUIData.MENU_COUNT; menu++) {
            for (Long menuItem : getData().getMenuItemsOrdered(menu)) {
                if (!order.contains(menuItem) && menuItem != MainUIData.MENU_ITEM_SUBSCRIPTION_GROUP) {
                    order.add(menuItem);
                }
            }
        }
        order.add(MainUIData.MENU_ITEM_SUBSCRIPTION_GROUP);
        getPrefs().setProfileData(DATA_KEY, oldMenuSettings(MainUIData.MENU_ITEM_DEFAULT & ~MainUIData.MENU_ITEM_SUBSCRIPTION_GROUP, order));
        MainUIData.resetInstanceForTesting();

        MainUIData data = getData();

        for (int menu : CARD_MENUS) {
            assertTrue("menu " + menu, data.isMenuItemEnabled(menu, MainUIData.MENU_ITEM_SUBSCRIPTION_GROUP));
            assertAboveTheSidebarOne(data, menu);
        }
    }

    /**
     * The enabled ones put in order: the others come after them, in their order
     */
    @Test
    public void menuItemsOrderPutsTheOthersAfterThem() {
        MainUIData data = getData();
        List<Long> rest = new ArrayList<>(data.getMenuItemsOrdered(MainUIData.MENU_VIDEOS));
        List<Long> order = Arrays.asList(MainUIData.MENU_ITEM_SHARE_QR_LINK, MainUIData.MENU_ITEM_PIN_TO_SIDEBAR);
        rest.removeAll(order);

        data.setMenuItemsOrder(MainUIData.MENU_VIDEOS, order);

        List<Long> result = data.getMenuItemsOrdered(MainUIData.MENU_VIDEOS);
        assertEquals(order, result.subList(0, order.size()));
        assertEquals(rest, result.subList(order.size(), result.size()));
    }

    @Test
    public void menuItemsOrderStaysAfterReload() {
        List<Long> order = Arrays.asList(MainUIData.MENU_ITEM_SHARE_QR_LINK, MainUIData.MENU_ITEM_PIN_TO_SIDEBAR);

        getData().setMenuItemsOrder(MainUIData.MENU_VIDEOS, order);
        ShadowLooper.shadowMainLooper().idle();
        MainUIData.resetInstanceForTesting();

        assertEquals(order, getData().getMenuItemsOrdered(MainUIData.MENU_VIDEOS).subList(0, order.size()));
    }

    @Test
    public void menuItemsOrderWithAnUnknownItemIsIgnored() {
        MainUIData data = getData();
        List<Long> before = new ArrayList<>(data.getMenuItemsOrdered(MainUIData.MENU_VIDEOS));

        data.setMenuItemsOrder(MainUIData.MENU_VIDEOS, Arrays.asList(MainUIData.MENU_ITEM_SHARE_QR_LINK, 0L)); // no item has it

        assertEquals(before, data.getMenuItemsOrdered(MainUIData.MENU_VIDEOS));
    }

    @Test
    public void menuItemsOrderWithAnItemTwiceIsIgnored() {
        MainUIData data = getData();
        List<Long> before = new ArrayList<>(data.getMenuItemsOrdered(MainUIData.MENU_VIDEOS));

        data.setMenuItemsOrder(MainUIData.MENU_VIDEOS, Arrays.asList(MainUIData.MENU_ITEM_SHARE_QR_LINK, MainUIData.MENU_ITEM_SHARE_QR_LINK));

        assertEquals(before, data.getMenuItemsOrdered(MainUIData.MENU_VIDEOS));
    }

    @Test
    public void menuItemsOrderWithAnItemOfAnotherMenuIsIgnored() {
        MainUIData data = getData();
        List<Long> before = new ArrayList<>(data.getMenuItemsOrdered(MainUIData.MENU_VIDEOS));

        data.setMenuItemsOrder(MainUIData.MENU_VIDEOS, Arrays.asList(MainUIData.MENU_ITEM_SHARE_QR_LINK, MainUIData.MENU_ITEM_MOVE_SECTION_UP));

        assertEquals(before, data.getMenuItemsOrdered(MainUIData.MENU_VIDEOS));
    }

    @Test
    public void eachMenuHasItsOwnItemsOn() {
        MainUIData data = getData();

        data.setMenuItemDisabled(MainUIData.MENU_VIDEOS, MainUIData.MENU_ITEM_SHARE_QR_LINK);

        assertFalse(data.isMenuItemEnabled(MainUIData.MENU_VIDEOS, MainUIData.MENU_ITEM_SHARE_QR_LINK));
        assertTrue(data.isMenuItemEnabled(MainUIData.MENU_SUBSCRIPTIONS, MainUIData.MENU_ITEM_SHARE_QR_LINK));
        assertTrue(data.isMenuItemEnabled(MainUIData.MENU_HISTORY, MainUIData.MENU_ITEM_SHARE_QR_LINK));
        assertTrue(data.isMenuItemEnabled(MainUIData.MENU_PLAYLISTS, MainUIData.MENU_ITEM_SHARE_QR_LINK));
    }

    @Test
    public void eachMenuHasItsOwnOrder() {
        MainUIData data = getData();
        List<Long> before = new ArrayList<>(data.getMenuItemsOrdered(MainUIData.MENU_HISTORY));
        List<Long> order = Arrays.asList(MainUIData.MENU_ITEM_SHARE_QR_LINK, MainUIData.MENU_ITEM_PIN_TO_SIDEBAR);

        data.setMenuItemsOrder(MainUIData.MENU_VIDEOS, order);

        assertEquals(order, data.getMenuItemsOrdered(MainUIData.MENU_VIDEOS).subList(0, order.size()));
        assertEquals(before, data.getMenuItemsOrdered(MainUIData.MENU_HISTORY));
    }

    /**
     * It's new there: not on until it's turned on
     */
    @Test
    public void notInterestedIsOffInSubscriptionsByDefault() {
        MainUIData data = getData();

        assertTrue(data.isMenuItemEnabled(MainUIData.MENU_VIDEOS, MainUIData.MENU_ITEM_NOT_INTERESTED));
        assertTrue(data.getMenuItemsOrdered(MainUIData.MENU_SUBSCRIPTIONS).contains(MainUIData.MENU_ITEM_NOT_INTERESTED));
        assertFalse(data.isMenuItemEnabled(MainUIData.MENU_SUBSCRIPTIONS, MainUIData.MENU_ITEM_NOT_INTERESTED));
    }

    @Test
    public void notInterestedTurnedOnInSubscriptionsStaysOn() {
        getData().setMenuItemEnabled(MainUIData.MENU_SUBSCRIPTIONS, MainUIData.MENU_ITEM_NOT_INTERESTED);
        ShadowLooper.shadowMainLooper().idle();
        MainUIData.resetInstanceForTesting();

        assertTrue(getData().isMenuItemEnabled(MainUIData.MENU_SUBSCRIPTIONS, MainUIData.MENU_ITEM_NOT_INTERESTED));
    }

    /**
     * Each menu lists only the items that can show up in it
     */
    @Test
    public void menusHaveOnlyTheirItems() {
        assertMenus(MainUIData.MENU_ITEM_NOT_INTERESTED, MainUIData.MENU_VIDEOS, MainUIData.MENU_SUBSCRIPTIONS);
        assertMenus(MainUIData.MENU_ITEM_NOT_RECOMMEND_CHANNEL, MainUIData.MENU_VIDEOS);
        assertMenus(MainUIData.MENU_ITEM_HIDE, MainUIData.MENU_VIDEOS, MainUIData.MENU_SUBSCRIPTIONS, MainUIData.MENU_HISTORY,
                MainUIData.MENU_PLAYLISTS);
        assertMenus(MainUIData.MENU_ITEM_REMOVE_FROM_HISTORY, MainUIData.MENU_HISTORY);
        assertMenus(MainUIData.MENU_ITEM_CLEAR_HISTORY, MainUIData.MENU_HISTORY, MainUIData.MENU_SIDEBAR);
        assertMenus(MainUIData.MENU_ITEM_RENAME_PLAYLIST, MainUIData.MENU_PLAYLISTS);
        assertMenus(MainUIData.MENU_ITEM_CREATE_PLAYLIST, MainUIData.MENU_PLAYLISTS, MainUIData.MENU_SIDEBAR);
        assertMenus(MainUIData.MENU_ITEM_MOVE_SECTION_UP, MainUIData.MENU_SIDEBAR);
        assertMenus(MainUIData.MENU_ITEM_UPDATE_CHECK, MainUIData.MENU_SIDEBAR);
        assertMenus(MainUIData.MENU_ITEM_PIN_TO_SIDEBAR, MainUIData.MENU_VIDEOS, MainUIData.MENU_SUBSCRIPTIONS,
                MainUIData.MENU_HISTORY, MainUIData.MENU_PLAYLISTS, MainUIData.MENU_SIDEBAR);
        assertMenus(MainUIData.MENU_ITEM_SHARE_LINK, MainUIData.MENU_VIDEOS, MainUIData.MENU_SUBSCRIPTIONS,
                MainUIData.MENU_HISTORY, MainUIData.MENU_PLAYLISTS);
        assertMenus(MainUIData.MENU_ITEM_EXIT_FROM_PIP); // always there, not in the settings
    }

    /**
     * Saved when Hide was only in Subscriptions: it's new to the other card menus, on there. Subscriptions keeps it as it was.
     */
    @Test
    public void hideIsAddedToTheOtherCardMenusOn() {
        SavedMenus saved = SavedMenus.oldDefaults();

        for (int menu : CARD_MENUS) {
            saved.orders.get(menu).remove((Long) MainUIData.MENU_ITEM_HIDE);
            saved.items[menu] &= ~MainUIData.MENU_ITEM_HIDE;
        }

        // Turned off in Subscriptions
        saved.orders.get(MainUIData.MENU_SUBSCRIPTIONS).add(MainUIData.MENU_ITEM_HIDE);
        saved.save();

        MainUIData data = getData();

        for (int menu : new int[] {MainUIData.MENU_VIDEOS, MainUIData.MENU_HISTORY, MainUIData.MENU_PLAYLISTS}) {
            assertTrue("menu " + menu, data.isMenuItemEnabled(menu, MainUIData.MENU_ITEM_HIDE));
            // Where it is by default: right above Mark as watched
            assertEquals("menu " + menu, data.getMenuItemIndex(menu, MainUIData.MENU_ITEM_MARK_AS_WATCHED) - 1,
                    data.getMenuItemIndex(menu, MainUIData.MENU_ITEM_HIDE));
        }

        assertFalse(data.isMenuItemEnabled(MainUIData.MENU_SUBSCRIPTIONS, MainUIData.MENU_ITEM_HIDE));
    }

    @Test
    public void providersAreInTheMenusOfTheirType() {
        for (ContextMenuProvider provider : new ContextMenuManager(RuntimeEnvironment.getApplication()).getProviders()) {
            if (provider.getMenuType() == ContextMenuProvider.MENU_TYPE_SECTION) {
                assertMenus(provider.getId(), MainUIData.MENU_SIDEBAR);
            } else {
                assertMenus(provider.getId(), MainUIData.MENU_VIDEOS, MainUIData.MENU_SUBSCRIPTIONS, MainUIData.MENU_HISTORY,
                        MainUIData.MENU_PLAYLISTS);
            }
        }
    }

    @Test
    public void anItemOfAnotherMenuIsNotTurnedOn() {
        MainUIData data = getData();

        data.setMenuItemEnabled(MainUIData.MENU_VIDEOS, MainUIData.MENU_ITEM_REMOVE_FROM_HISTORY);

        assertFalse(data.isMenuItemEnabled(MainUIData.MENU_VIDEOS, MainUIData.MENU_ITEM_REMOVE_FROM_HISTORY));
    }

    /**
     * In the order it had before it followed one
     */
    @Test
    public void sidebarMenuStartsInItsOldOrder() {
        List<Long> order = getData().getMenuItemsOrdered(MainUIData.MENU_SIDEBAR);

        assertEquals(Arrays.asList(MainUIData.MENU_ITEM_PIN_TO_SIDEBAR, MainUIData.MENU_ITEM_ADD_TO_HOME_SCREEN,
                MainUIData.MENU_ITEM_ADD_TO_HOME_ROWS, MainUIData.MENU_ITEM_SELECT_ACCOUNT, MainUIData.MENU_ITEM_MOVE_SECTION_UP,
                MainUIData.MENU_ITEM_MOVE_SECTION_DOWN, MainUIData.MENU_ITEM_RENAME_SECTION, MainUIData.MENU_ITEM_CREATE_PLAYLIST,
                MainUIData.MENU_ITEM_CREATE_LOCAL_PLAYLIST, MainUIData.MENU_ITEM_TOGGLE_HISTORY, MainUIData.MENU_ITEM_CLEAR_HISTORY,
                MainUIData.MENU_ITEM_UPDATE_CHECK), order.subList(0, 12));
    }

    /**
     * Saved before each menu had its own: the items on and the order of all of them, as far as the menu has them.
     * The sidebar one keeps its fixed order. Not interested is new to Subscriptions: off there.
     */
    @Test
    public void menusStartFromTheSettingsOfAllOfThem() {
        long menuItems = (MainUIData.MENU_ITEM_DEFAULT | MainUIData.MENU_ITEM_LIKE) & ~MainUIData.MENU_ITEM_SHARE_QR_LINK
                & ~MainUIData.MENU_ITEM_MOVE_SECTION_UP;
        // All the items, or the missing ones would be added with their default
        List<Long> order = new ArrayList<>();
        order.add(MainUIData.MENU_ITEM_SHARE_LINK);
        order.add(MainUIData.MENU_ITEM_EXIT_FROM_PIP);
        for (int menu = 0; menu < MainUIData.MENU_COUNT; menu++) {
            for (Long menuItem : getData().getMenuItemsOrdered(menu)) {
                if (!order.contains(menuItem)) {
                    order.add(menuItem);
                }
            }
        }
        getPrefs().setProfileData(DATA_KEY, oldMenuSettings(menuItems, order));
        MainUIData.resetInstanceForTesting();

        MainUIData data = getData();

        for (int menu : new int[] {MainUIData.MENU_VIDEOS, MainUIData.MENU_SUBSCRIPTIONS, MainUIData.MENU_HISTORY, MainUIData.MENU_PLAYLISTS}) {
            assertTrue("menu " + menu, data.isMenuItemEnabled(menu, MainUIData.MENU_ITEM_LIKE));
            assertFalse("menu " + menu, data.isMenuItemEnabled(menu, MainUIData.MENU_ITEM_SHARE_QR_LINK));
            assertEquals("menu " + menu, 0, data.getMenuItemIndex(menu, MainUIData.MENU_ITEM_SHARE_LINK));
            assertEquals("menu " + menu, -1, data.getMenuItemIndex(menu, MainUIData.MENU_ITEM_UPDATE_CHECK));
        }

        assertTrue(data.isMenuItemEnabled(MainUIData.MENU_VIDEOS, MainUIData.MENU_ITEM_NOT_INTERESTED));
        assertFalse(data.isMenuItemEnabled(MainUIData.MENU_SUBSCRIPTIONS, MainUIData.MENU_ITEM_NOT_INTERESTED));
        assertFalse(data.isMenuItemEnabled(MainUIData.MENU_SIDEBAR, MainUIData.MENU_ITEM_MOVE_SECTION_UP));
        assertTrue(data.isMenuItemEnabled(MainUIData.MENU_SIDEBAR, MainUIData.MENU_ITEM_MOVE_SECTION_DOWN));
        assertEquals(0, data.getMenuItemIndex(MainUIData.MENU_SIDEBAR, MainUIData.MENU_ITEM_PIN_TO_SIDEBAR));
        assertEquals(-1, data.getMenuItemIndex(MainUIData.MENU_SIDEBAR, MainUIData.MENU_ITEM_SHARE_LINK));
    }

    /**
     * Child mode: all off, then its own on in each menu that has them, and back to the defaults
     */
    @Test
    public void allMenusAtOnce() {
        MainUIData data = getData();

        data.setAllMenuItemsDisabled();
        data.setMenuItemsEnabled(MainUIData.MENU_ITEM_PLAY_NEXT);

        assertTrue(data.isMenuItemEnabled(MainUIData.MENU_HISTORY, MainUIData.MENU_ITEM_PLAY_NEXT));
        assertFalse(data.isMenuItemEnabled(MainUIData.MENU_HISTORY, MainUIData.MENU_ITEM_REMOVE_FROM_HISTORY));
        assertFalse(data.isMenuItemEnabled(MainUIData.MENU_SIDEBAR, MainUIData.MENU_ITEM_PLAY_NEXT));

        // None but its own, the ones past the int bits too
        for (int menu = 0; menu < MainUIData.MENU_COUNT; menu++) {
            for (Long menuItem : data.getMenuItemsOrdered(menu)) {
                assertEquals("menu " + menu + " item " + menuItem, menuItem == MainUIData.MENU_ITEM_PLAY_NEXT,
                        data.isMenuItemEnabled(menu, menuItem));
            }
        }

        data.setDefaultMenuItemsEnabled();

        assertTrue(data.isMenuItemEnabled(MainUIData.MENU_HISTORY, MainUIData.MENU_ITEM_REMOVE_FROM_HISTORY));
        assertTrue(data.isMenuItemEnabled(MainUIData.MENU_HISTORY, MainUIData.MENU_ITEM_SUBSCRIPTION_GROUP));
        assertTrue(data.isMenuItemEnabled(MainUIData.MENU_VIDEOS, MainUIData.MENU_ITEM_NOT_INTERESTED));
        assertFalse(data.isMenuItemEnabled(MainUIData.MENU_SUBSCRIPTIONS, MainUIData.MENU_ITEM_NOT_INTERESTED));
    }

    private static void assertAboveTheSidebarOne(MainUIData data, int menu) {
        assertEquals("menu " + menu, data.getMenuItemIndex(menu, MainUIData.MENU_ITEM_PIN_TO_SIDEBAR) - 1,
                data.getMenuItemIndex(menu, MainUIData.MENU_ITEM_SUBSCRIPTION_GROUP));
    }

    private static void assertMenus(long menuItem, int... menus) {
        for (int menu = 0; menu < MainUIData.MENU_COUNT; menu++) {
            assertEquals("menu " + menu + " item " + menuItem, contains(menus, menu),
                    getData().getMenuItemsOrdered(menu).contains(menuItem));
        }
    }

    /**
     * Saved like MainUIData did before each menu had its own items and order
     */
    private static String oldMenuSettings(long menuItems, List<Long> menuItemsOrdered) {
        Object[] data = new Object[18];
        data[12] = menuItems;
        data[17] = Helpers.mergeList(menuItemsOrdered);
        return Helpers.mergeData(data);
    }

    /**
     * Each menu's items on and their order, saved like MainUIData did before the subscription group item was on by default
     */
    private static class SavedMenus {
        final long[] items = new long[MainUIData.MENU_COUNT];
        final List<List<Long>> orders = new ArrayList<>();

        /**
         * The defaults then: the subscription group item last and off in each card menu
         */
        static SavedMenus oldDefaults() {
            MainUIData data = getData();
            SavedMenus result = new SavedMenus();

            for (int menu = 0; menu < MainUIData.MENU_COUNT; menu++) {
                List<Long> order = new ArrayList<>(data.getMenuItemsOrdered(menu));

                for (Long menuItem : order) {
                    if (data.isMenuItemEnabled(menu, menuItem)) {
                        result.items[menu] |= menuItem;
                    }
                }

                if (order.remove((Long) MainUIData.MENU_ITEM_SUBSCRIPTION_GROUP)) {
                    order.add(MainUIData.MENU_ITEM_SUBSCRIPTION_GROUP);
                    result.items[menu] &= ~MainUIData.MENU_ITEM_SUBSCRIPTION_GROUP;
                }

                result.orders.add(order);
            }

            return result;
        }

        /**
         * Without the value after the menus (31): that it was moved
         */
        void save() {
            Object[] data = new Object[31];
            List<Long> menuItems = new ArrayList<>();

            for (long menuItem : items) {
                menuItems.add(menuItem);
            }

            data[25] = Helpers.mergeList(menuItems);

            for (int menu = 0; menu < MainUIData.MENU_COUNT; menu++) {
                data[26 + menu] = Helpers.mergeList(orders.get(menu));
            }

            getPrefs().setProfileData(DATA_KEY, Helpers.mergeData(data));
            MainUIData.resetInstanceForTesting();
        }
    }

    /**
     * The hide-unused-sidebar setting (UTB-859): 14 days by default, the chosen value is kept across a restart, and a value that is no
     * choice falls back to the default
     */
    @Test
    public void sidebarHideAfterDaysIsPersisted() {
        assertEquals(14, getData().getSidebarHideAfterDays());

        getData().setSidebarHideAfterDays(30);
        ShadowLooper.shadowMainLooper().idle();
        MainUIData.resetInstanceForTesting();

        assertEquals(30, getData().getSidebarHideAfterDays());

        getData().setSidebarHideAfterDays(0);
        ShadowLooper.shadowMainLooper().idle();
        MainUIData.resetInstanceForTesting();

        assertEquals(0, getData().getSidebarHideAfterDays());

        getData().setSidebarHideAfterDays(1);
        ShadowLooper.shadowMainLooper().idle();
        MainUIData.resetInstanceForTesting();

        assertEquals(1, getData().getSidebarHideAfterDays());

        getData().setSidebarHideAfterDays(10);

        assertEquals(14, getData().getSidebarHideAfterDays());
    }

    /**
     * Saved like MainUIData does, the values after the color scheme left out: the defaults
     */
    private static String sharedSettings(ColorScheme scheme) {
        return Helpers.mergeData(null, 1.0f, 1.0f, scheme.id);
    }

    private static ColorScheme getOtherScheme(MainUIData data, int... ids) {
        for (ColorScheme scheme : data.getColorSchemes()) {
            if (!contains(ids, scheme.id)) {
                return scheme;
            }
        }

        throw new AssertionError("No other color scheme");
    }

    private static boolean contains(int[] ids, int id) {
        for (int item : ids) {
            if (item == id) {
                return true;
            }
        }

        return false;
    }

    private static void clearSaved() {
        TestAccounts.clearSaved(getPrefs(), DATA_KEY);
        MainUIData.resetInstanceForTesting();
    }

    private static AppPrefs getPrefs() {
        return AppPrefs.instance(RuntimeEnvironment.getApplication());
    }

    private static MainUIData getData() {
        return MainUIData.instance(RuntimeEnvironment.getApplication());
    }
}
