package com.liskovsoft.smartyoutubetv2.common.prefs;

import android.annotation.SuppressLint;
import com.liskovsoft.smartyoutubetv2.common.prefs.common.PendingSave;
import android.content.Context;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.os.Build;
import android.text.TextUtils;

import com.liskovsoft.sharedutils.helpers.Helpers;
import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.dialogs.menu.providers.ContextMenuManager;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.dialogs.menu.providers.ContextMenuProvider;
import com.liskovsoft.smartyoutubetv2.common.prefs.AppPrefs.ProfileChangeListener;
import com.liskovsoft.smartyoutubetv2.common.prefs.common.DataChangeBase;
import com.liskovsoft.smartyoutubetv2.common.utils.ClickbaitRemover;
import com.liskovsoft.smartyoutubetv2.common.utils.Utils;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotSidebarUsage;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

public class MainUIData extends DataChangeBase implements ProfileChangeListener {
    static final String MAIN_UI_DATA = "main_ui_data2";
    public static final int CARD_PREVIEW_DISABLED = 0;
    public static final int CARD_PREVIEW_MUTED = 1;
    public static final int CARD_PREVIEW_FULL = 2;
    public static final int CHANNEL_SORTING_NEW_CONTENT = 0;
    public static final int CHANNEL_SORTING_NAME = 1;
    public static final int CHANNEL_SORTING_DEFAULT = 2;
    public static final int CHANNEL_SORTING_LAST_VIEWED = 3;
    public static final int CHANNEL_SORTING_NAME2 = 4;
    public static final int PLAYLISTS_STYLE_GRID = 0;
    public static final int PLAYLISTS_STYLE_ROWS = 1;
    public static final long MENU_ITEM_RECENT_PLAYLIST = 1;
    public static final long MENU_ITEM_ADD_TO_QUEUE = 1 << 1;
    public static final long MENU_ITEM_PIN_TO_SIDEBAR = 1 << 2;
    public static final long MENU_ITEM_SHARE_LINK = 1 << 3;
    public static final long MENU_ITEM_SELECT_ACCOUNT = 1 << 4;
    public static final long MENU_ITEM_NOT_INTERESTED = 1 << 5;
    public static final long MENU_ITEM_REMOVE_FROM_HISTORY = 1 << 6;
    public static final long MENU_ITEM_MOVE_SECTION_UP = 1 << 7;
    public static final long MENU_ITEM_MOVE_SECTION_DOWN = 1 << 8;
    public static final long MENU_ITEM_OPEN_DESCRIPTION = 1 << 9;
    public static final long MENU_ITEM_RENAME_SECTION = 1 << 10;
    public static final long MENU_ITEM_PLAY_VIDEO = 1 << 11;
    public static final long MENU_ITEM_SAVE_REMOVE_PLAYLIST = 1 << 12;
    public static final long MENU_ITEM_ADD_TO_PLAYLIST = 1 << 13;
    public static final long MENU_ITEM_SUBSCRIBE = 1 << 14;
    public static final long MENU_ITEM_CREATE_PLAYLIST = 1 << 15;
    public static final long MENU_ITEM_STREAM_REMINDER = 1 << 16;
    public static final long MENU_ITEM_ADD_TO_NEW_PLAYLIST = 1 << 17;
    public static final long MENU_ITEM_SHARE_EMBED_LINK = 1 << 18;
    public static final long MENU_ITEM_SHOW_QUEUE = 1 << 19;
    public static final long MENU_ITEM_PLAYLIST_ORDER = 1 << 20;
    public static final long MENU_ITEM_TOGGLE_HISTORY = 1 << 21;
    public static final long MENU_ITEM_CLEAR_HISTORY = 1 << 22;
    public static final long MENU_ITEM_UPDATE_CHECK = 1 << 23;
    public static final long MENU_ITEM_OPEN_CHANNEL = 1 << 24;
    // Hide, the app's own (see HiddenVideosData). Was the Hide of Subscriptions and Notifications only: saved by its bit, as it was.
    public static final long MENU_ITEM_HIDE = 1 << 25;
    public static final long MENU_ITEM_PLAY_VIDEO_INCOGNITO = 1 << 26;
    public static final long MENU_ITEM_MARK_AS_WATCHED = 1 << 27;
    public static final long MENU_ITEM_EXCLUDE_FROM_CONTENT_BLOCK = 1 << 28;
    public static final long MENU_ITEM_OPEN_PLAYLIST = 1 << 29;
    public static final long MENU_ITEM_EXIT_FROM_PIP = 1 << 30;
    public static final long MENU_ITEM_OPEN_COMMENTS = 1L << 31;
    public static final long MENU_ITEM_SHARE_QR_LINK = 1L << 32;
    public static final long MENU_ITEM_PLAY_NEXT = 1L << 33;
    public static final long MENU_ITEM_RENAME_PLAYLIST = 1L << 34;
    public static final long MENU_ITEM_NOT_RECOMMEND_CHANNEL = 1L << 35;
    public static final long MENU_ITEM_PLAY_FROM_START = 1L << 36;
    public static final long MENU_ITEM_BLOCK_CHANNEL = 1L << 37;
    public static final long MENU_ITEM_ADD_TO_WATCH_LATER = 1L << 38;
    public static final long MENU_ITEM_HIDE_KEYWORDS = 1L << 39;
    public static final long MENU_ITEM_COPY_PLAYLIST_TO_YOUTUBE = 1L << 40;
    public static final long MENU_ITEM_CREATE_LOCAL_PLAYLIST = 1L << 41;
    public static final long MENU_ITEM_ADD_TO_HOME_SCREEN = 1L << 42;
    public static final long MENU_ITEM_REPORT_AI_CHANNEL = 1L << 43;
    public static final long MENU_ITEM_ADD_TO_HOME_ROWS = 1L << 44;
    public static final long MENU_ITEM_LIKE = 1L << 45;
    public static final long MENU_ITEM_EXCLUDE_CHANNEL_FROM_HIDING = 1L << 46;
    // The id of ChannelGroupMenuProvider (see ContextMenuManager), not an item of its own
    public static final long MENU_ITEM_SUBSCRIPTION_GROUP = 1L << 50;
    public static final int TOP_BUTTON_BROWSE_ACCOUNTS = 1;
    public static final int TOP_BUTTON_CHANGE_LANGUAGE = 1 << 1;
    public static final int TOP_BUTTON_SEARCH = 1 << 2;
    public static final int TOP_BUTTON_DEFAULT = TOP_BUTTON_SEARCH | TOP_BUTTON_BROWSE_ACCOUNTS;
    public static final long UI_TWEAK_ROUNDED_CORNERS = 1;
    public static final long MENU_ITEM_DEFAULT = MENU_ITEM_PIN_TO_SIDEBAR | MENU_ITEM_NOT_INTERESTED | MENU_ITEM_NOT_RECOMMEND_CHANNEL
            | MENU_ITEM_REMOVE_FROM_HISTORY | MENU_ITEM_BLOCK_CHANNEL | MENU_ITEM_MOVE_SECTION_UP | MENU_ITEM_MOVE_SECTION_DOWN
            | MENU_ITEM_RENAME_SECTION | MENU_ITEM_SAVE_REMOVE_PLAYLIST | MENU_ITEM_ADD_TO_PLAYLIST | MENU_ITEM_CREATE_PLAYLIST
            | MENU_ITEM_RENAME_PLAYLIST | MENU_ITEM_ADD_TO_NEW_PLAYLIST | MENU_ITEM_STREAM_REMINDER | MENU_ITEM_PLAYLIST_ORDER
            | MENU_ITEM_OPEN_CHANNEL | MENU_ITEM_HIDE | MENU_ITEM_PLAY_NEXT | MENU_ITEM_OPEN_PLAYLIST
            | MENU_ITEM_SUBSCRIBE | MENU_ITEM_CLEAR_HISTORY | MENU_ITEM_HIDE_KEYWORDS | MENU_ITEM_COPY_PLAYLIST_TO_YOUTUBE
            | MENU_ITEM_CREATE_LOCAL_PLAYLIST | MENU_ITEM_ADD_TO_HOME_SCREEN | MENU_ITEM_REPORT_AI_CHANNEL | MENU_ITEM_ADD_TO_HOME_ROWS
            | MENU_ITEM_SHARE_QR_LINK | MENU_ITEM_MARK_AS_WATCHED | MENU_ITEM_EXCLUDE_CHANNEL_FROM_HIDING | MENU_ITEM_SUBSCRIPTION_GROUP;
    private static final Long[] MENU_ITEM_DEFAULT_ORDER = {
            MENU_ITEM_EXIT_FROM_PIP, MENU_ITEM_PLAY_VIDEO, MENU_ITEM_PLAY_VIDEO_INCOGNITO, MENU_ITEM_PLAY_FROM_START, MENU_ITEM_REMOVE_FROM_HISTORY,
            MENU_ITEM_STREAM_REMINDER, MENU_ITEM_RECENT_PLAYLIST, MENU_ITEM_ADD_TO_WATCH_LATER, MENU_ITEM_LIKE, MENU_ITEM_ADD_TO_PLAYLIST, MENU_ITEM_CREATE_PLAYLIST,
            MENU_ITEM_CREATE_LOCAL_PLAYLIST, MENU_ITEM_RENAME_PLAYLIST, MENU_ITEM_COPY_PLAYLIST_TO_YOUTUBE, MENU_ITEM_ADD_TO_NEW_PLAYLIST, MENU_ITEM_NOT_INTERESTED, MENU_ITEM_NOT_RECOMMEND_CHANNEL, MENU_ITEM_BLOCK_CHANNEL, MENU_ITEM_REPORT_AI_CHANNEL, MENU_ITEM_HIDE_KEYWORDS,
            MENU_ITEM_EXCLUDE_CHANNEL_FROM_HIDING, MENU_ITEM_HIDE, MENU_ITEM_MARK_AS_WATCHED, MENU_ITEM_PLAYLIST_ORDER, MENU_ITEM_PLAY_NEXT, MENU_ITEM_ADD_TO_QUEUE,
            MENU_ITEM_SHOW_QUEUE, MENU_ITEM_OPEN_CHANNEL, MENU_ITEM_OPEN_PLAYLIST, MENU_ITEM_SUBSCRIBE, MENU_ITEM_EXCLUDE_FROM_CONTENT_BLOCK,
            MENU_ITEM_SUBSCRIPTION_GROUP, MENU_ITEM_PIN_TO_SIDEBAR, MENU_ITEM_ADD_TO_HOME_ROWS, MENU_ITEM_ADD_TO_HOME_SCREEN, MENU_ITEM_SAVE_REMOVE_PLAYLIST, MENU_ITEM_OPEN_DESCRIPTION, MENU_ITEM_OPEN_COMMENTS, MENU_ITEM_SHARE_LINK,
            MENU_ITEM_SHARE_EMBED_LINK, MENU_ITEM_SHARE_QR_LINK, MENU_ITEM_SELECT_ACCOUNT, MENU_ITEM_TOGGLE_HISTORY, MENU_ITEM_CLEAR_HISTORY,
            MENU_ITEM_MOVE_SECTION_UP, MENU_ITEM_MOVE_SECTION_DOWN, MENU_ITEM_RENAME_SECTION, MENU_ITEM_UPDATE_CHECK
    };
    // The context menus, each with its own items and their order. The one of a card is by where it is (see VideoMenuPresenter.getCardMenu).
    public static final int MENU_VIDEOS = 0; // the cards of the other places: Home, Search, the channels, the player...
    public static final int MENU_SUBSCRIPTIONS = 1; // the cards of Subscriptions, the section or its row of Home, and of Notifications
    public static final int MENU_HISTORY = 2;
    public static final int MENU_PLAYLISTS = 3;
    public static final int MENU_SIDEBAR = 4; // a section of the sidebar
    public static final int MENU_COUNT = 5;
    // The items of the menu of any card. Not Return to background video: it's always there.
    private static final long CARD_MENU_ITEMS = MENU_ITEM_PLAY_VIDEO | MENU_ITEM_PLAY_VIDEO_INCOGNITO | MENU_ITEM_PLAY_FROM_START
            | MENU_ITEM_STREAM_REMINDER | MENU_ITEM_RECENT_PLAYLIST | MENU_ITEM_ADD_TO_WATCH_LATER | MENU_ITEM_LIKE | MENU_ITEM_ADD_TO_PLAYLIST
            | MENU_ITEM_ADD_TO_NEW_PLAYLIST | MENU_ITEM_BLOCK_CHANNEL | MENU_ITEM_REPORT_AI_CHANNEL | MENU_ITEM_HIDE_KEYWORDS
            | MENU_ITEM_EXCLUDE_CHANNEL_FROM_HIDING | MENU_ITEM_HIDE | MENU_ITEM_MARK_AS_WATCHED | MENU_ITEM_PLAY_NEXT | MENU_ITEM_ADD_TO_QUEUE
            | MENU_ITEM_SHOW_QUEUE | MENU_ITEM_OPEN_CHANNEL | MENU_ITEM_OPEN_PLAYLIST | MENU_ITEM_SUBSCRIBE | MENU_ITEM_EXCLUDE_FROM_CONTENT_BLOCK
            | MENU_ITEM_SUBSCRIPTION_GROUP
            | MENU_ITEM_PIN_TO_SIDEBAR | MENU_ITEM_ADD_TO_HOME_ROWS | MENU_ITEM_ADD_TO_HOME_SCREEN | MENU_ITEM_SAVE_REMOVE_PLAYLIST | MENU_ITEM_OPEN_DESCRIPTION
            | MENU_ITEM_OPEN_COMMENTS | MENU_ITEM_SHARE_LINK | MENU_ITEM_SHARE_EMBED_LINK | MENU_ITEM_SHARE_QR_LINK
            | MENU_ITEM_SELECT_ACCOUNT | MENU_ITEM_TOGGLE_HISTORY;
    // In the order the menu of a section had before it followed one
    private static final Long[] SIDEBAR_MENU_DEFAULT_ORDER = {
            MENU_ITEM_PIN_TO_SIDEBAR, MENU_ITEM_ADD_TO_HOME_SCREEN, MENU_ITEM_ADD_TO_HOME_ROWS, MENU_ITEM_SELECT_ACCOUNT,
            MENU_ITEM_MOVE_SECTION_UP, MENU_ITEM_MOVE_SECTION_DOWN, MENU_ITEM_RENAME_SECTION, MENU_ITEM_CREATE_PLAYLIST,
            MENU_ITEM_CREATE_LOCAL_PLAYLIST, MENU_ITEM_TOGGLE_HISTORY, MENU_ITEM_CLEAR_HISTORY, MENU_ITEM_UPDATE_CHECK
    };
    public static final long UI_TWEAK_DEFAULT = UI_TWEAK_ROUNDED_CORNERS;
    /**
     * The look and navigation of the app (User interface > Skin, see SkinRegistry of the app). Persisted: never change or reuse one.
     */
    public static final int SKIN_CLASSIC = 0;
    public static final int SKIN_MODERN = 1;
    public static final int SKIN_HYBRID = 2;
    @SuppressLint("StaticFieldLeak")
    private static MainUIData sInstance;
    private final Context mContext;
    private final AppPrefs mPrefs;
    private boolean mIsCardMultilineTitleEnabled;
    private boolean mIsCardMultilineSubtitleEnabled;
    private boolean mIsCardTextAutoScrollEnabled;
    private int mCardTitleLinesNum;
    private float mUIScale;
    private float mVideoGridScale;
    private final List<ColorScheme> mColorSchemes = new ArrayList<>();
    private int mColorSchemeId;
    private int mChannelCategorySorting;
    private int mPlaylistsStyle;
    private boolean mIsUploadsOldLookEnabled;
    private boolean mIsUploadsAutoLoadEnabled;
    private float mCardTextScrollSpeed;
    // The items of all the menus, from before each had its own (see restoreMenus)
    private long mMenuItems;
    private int mTopButtons;
    private int mThumbQuality;
    private List<Long> mMenuItemsOrdered;
    // By the menu (see MENU_VIDEOS...): the items on, and all of its items in their order
    private final long[] mMenuItemsByMenu = new long[MENU_COUNT];
    private final List<List<Long>> mMenuItemsOrderedByMenu = new ArrayList<>();
    private boolean mIsChannelsFilterEnabled;
    private boolean mIsChannelSearchBarEnabled;
    private boolean mIsPinnedChannelRowsEnabled;
    private int mCardPreviewType;
    private final PendingSave mPersistStateInt = new PendingSave(this::persistStateInt);
    private boolean mIsUnlocalizedTitlesEnabled;
    private long mUiTweaks;
    private boolean mIsShortsDateEnabled;
    private int mSkinId;
    private int mSidebarHideAfterDays = UtubotSidebarUsage.DEFAULT_HIDE_AFTER_DAYS;

    private MainUIData(Context context) {
        mContext = context;
        mPrefs = AppPrefs.instance(context);
        mPrefs.addListener(this);
        initColorSchemes();
        restoreState();
    }

    public static MainUIData instance(Context context) {
        if (sInstance == null) {
            sInstance = new MainUIData(context.getApplicationContext());
        }

        return sInstance;
    }

    public boolean isCardMultilineTitleEnabled() {
        return mIsCardMultilineTitleEnabled;
    }

    public void setCardMultilineTitleEnabled(boolean enable) {
        mIsCardMultilineTitleEnabled = enable;
        persistState();
    }

    public boolean isCardMultilineSubtitleEnabled() {
        return mIsCardMultilineSubtitleEnabled;
    }

    public void setCardMultilineSubtitleEnabled(boolean enable) {
        mIsCardMultilineSubtitleEnabled = enable;
        persistState();
    }

    public boolean isCardTextAutoScrollEnabled() {
        return mIsCardTextAutoScrollEnabled;
    }

    public void setCardTextAutoScrollEnabled(boolean enable) {
        mIsCardTextAutoScrollEnabled = enable;
        persistState();
    }

    public int getCardTitleLinesNum() {
        return mCardTitleLinesNum;
    }

    public void setCartTitleLinesNum(int lines) {
        mCardTitleLinesNum = lines;
        persistState();
    }

    public int getThumbQuality() {
        return mThumbQuality;
    }

    public void setThumbQuality(int quality) {
        mThumbQuality = quality;
        persistState();
    }

    public float getVideoGridScale() {
        // Fixing the bug with chaotic cards positioning on Android 4.4 devices.
        return Build.VERSION.SDK_INT <= 19 ? 1.2f : mVideoGridScale;
    }

    public void setVideoGridScale(float scale) {
        mVideoGridScale = scale;

        persistState();
    }

    public float getUIScale() {
        return mUIScale;
    }

    public void setUIScale(float scale) {
        mUIScale = scale;

        persistState();
    }

    public List<ColorScheme> getColorSchemes() {
        return mColorSchemes;
    }

    public ColorScheme getColorScheme() {
        for (ColorScheme scheme : mColorSchemes) {
            if (scheme.id == mColorSchemeId) {
                return scheme;
            }
        }

        return mColorSchemes.get(0);
    }

    public void setColorScheme(ColorScheme scheme) {
        mColorSchemeId = scheme.id;
        persistState();
    }

    public int getChannelCategorySorting() {
        return mChannelCategorySorting;
    }

    public void setChannelCategorySorting(int type) {
        mChannelCategorySorting = type;
        persistState();
    }

    public int getPlaylistsStyle() {
        return mPlaylistsStyle;
    }

    public void setPlaylistsStyle(int type) {
        mPlaylistsStyle = type;
        persistState();
    }

    public boolean isUploadsOldLookEnabled() {
        return mIsUploadsOldLookEnabled;
    }

    public void setUploadsOldLookEnabled(boolean enable) {
        mIsUploadsOldLookEnabled = enable;
        persistState();
    }

    public boolean isChannelsFilterEnabled() {
        return mIsChannelsFilterEnabled;
    }

    public void setChannelsFilterEnabled(boolean enable) {
        mIsChannelsFilterEnabled = enable;
        persistState();
    }

    public boolean isPinnedChannelRowsEnabled() {
        return mIsPinnedChannelRowsEnabled;
    }

    public void setPinnedChannelRowsEnabled(boolean enable) {
        mIsPinnedChannelRowsEnabled = enable;
        persistState();
    }

    public boolean isChannelSearchBarEnabled() {
        return mIsChannelSearchBarEnabled;
    }

    public void setChannelSearchBarEnabled(boolean enable) {
        mIsChannelSearchBarEnabled = enable;
        persistState();
    }

    public boolean isUploadsAutoLoadEnabled() {
        return mIsUploadsAutoLoadEnabled;
    }

    public void setUploadsAutoLoadEnabled(boolean enable) {
        mIsUploadsAutoLoadEnabled = enable;
        persistState();
    }

    public float getCardTextScrollSpeed() {
        return mCardTextScrollSpeed;
    }

    public void setCardTextScrollSpeed(float factor) {
        mCardTextScrollSpeed = factor;

        setCardTextAutoScrollEnabled(true);

        persistState();
    }

    /**
     * In the menu (see MENU_VIDEOS...). One it doesn't have isn't.
     */
    public boolean isMenuItemEnabled(int menu, long menuItems) {
        return (mMenuItemsByMenu[menu] & menuItems) == menuItems;
    }

    /**
     * In the menu, the ones it has
     */
    public void setMenuItemEnabled(int menu, long menuItems) {
        mMenuItemsByMenu[menu] |= menuItems & getMenuItems(menu);
        persistState();
    }

    public void setMenuItemDisabled(int menu, long menuItems) {
        mMenuItemsByMenu[menu] &= ~menuItems;
        persistState();
    }

    /**
     * In each menu that has them, e.g. for Child mode
     */
    public void setMenuItemsEnabled(long menuItems) {
        for (int menu = 0; menu < MENU_COUNT; menu++) {
            mMenuItemsByMenu[menu] |= menuItems & getMenuItems(menu);
        }
        persistState();
    }

    /**
     * In each menu
     */
    public void setMenuItemsDisabled(long menuItems) {
        for (int menu = 0; menu < MENU_COUNT; menu++) {
            mMenuItemsByMenu[menu] &= ~menuItems;
        }
        persistState();
    }

    /**
     * Every item of each menu, e.g. for Child mode. The ones past the int bits too (see MENU_ITEM_SUBSCRIPTION_GROUP).
     */
    public void setAllMenuItemsDisabled() {
        setMenuItemsDisabled(~0L);
    }

    /**
     * The ones each menu has on by default (see getDefaultMenuItems)
     */
    public void setDefaultMenuItemsEnabled() {
        for (int menu = 0; menu < MENU_COUNT; menu++) {
            mMenuItemsByMenu[menu] |= getDefaultMenuItems(menu) & getMenuItems(menu);
        }
        persistState();
    }

    /**
     * All the items of the menu, the ones off too
     */
    public List<Long> getMenuItemsOrdered(int menu) {
        return Collections.unmodifiableList(mMenuItemsOrderedByMenu.get(menu));
    }

    public int getMenuItemIndex(int menu, long menuItem) {
        return mMenuItemsOrderedByMenu.get(menu).indexOf(menuItem);
    }

    /**
     * Items of the menu in a new order, e.g. the enabled ones. The others come after them, in their order.
     * Left as they are when one isn't an item of the menu or one is there twice.
     */
    public void setMenuItemsOrder(int menu, List<Long> menuItems) {
        List<Long> menuItemsOrdered = mMenuItemsOrderedByMenu.get(menu);

        if (menuItems == null || !menuItemsOrdered.containsAll(menuItems) || new HashSet<>(menuItems).size() != menuItems.size()) {
            return;
        }

        List<Long> result = new ArrayList<>(menuItems);

        for (Long menuItem : menuItemsOrdered) {
            if (!result.contains(menuItem)) {
                result.add(menuItem);
            }
        }

        if (result.equals(menuItemsOrdered)) {
            return;
        }

        menuItemsOrdered.clear();
        menuItemsOrdered.addAll(result);

        persistState();
    }

    /**
     * All the items of the menu, at once
     */
    private long getMenuItems(int menu) {
        long result = 0;

        for (Long menuItem : mMenuItemsOrderedByMenu.get(menu)) {
            result |= menuItem;
        }

        return result;
    }

    public boolean isTopButtonEnabled(int button) {
        return (mTopButtons & button) == button;
    }

    public void setTopButtonEnabled(int button) {
        mTopButtons |= button;
        persistState();
    }

    public void setTopButtonDisabled(int button) {
        mTopButtons &= ~button;
        persistState();
    }

    public int getCardPreviewType() {
        return mCardPreviewType;
    }

    public void setCardPreviewType(int type) {
        mCardPreviewType = type;
        persistState();
    }

    public boolean isUnlocalizedTitlesEnabled() {
        return mIsUnlocalizedTitlesEnabled;
    }

    public void setUnlocalizedTitlesEnabled(boolean enabled) {
        mIsUnlocalizedTitlesEnabled = enabled;
        persistState();
    }

    /**
     * The cards of shorts show the date, looked up since they come without it (see ShortsDateManager)
     */
    public boolean isShortsDateEnabled() {
        return mIsShortsDateEnabled;
    }

    public void setShortsDateEnabled(boolean enabled) {
        mIsShortsDateEnabled = enabled;
        persistState();
    }

    /**
     * The skin picked, of this account. The one the app shows can lag behind it (see Skins.getAppliedSkinId).
     */
    public int getSkinId() {
        return mSkinId;
    }

    public void setSkinId(int skinId) {
        mSkinId = skinId;
        persistState();
    }

    /**
     * Days a sidebar section can go unused before it's hidden behind the More item; 0 is Off (UTB-859)
     */
    public int getSidebarHideAfterDays() {
        return mSidebarHideAfterDays;
    }

    public void setSidebarHideAfterDays(int days) {
        mSidebarHideAfterDays = UtubotSidebarUsage.isChoice(days) ? days : UtubotSidebarUsage.DEFAULT_HIDE_AFTER_DAYS;
        persistState();
    }

    public boolean isUiTweakEnabled(long uiTweaks) {
        return (mUiTweaks & uiTweaks) == uiTweaks;
    }

    public void setUiTweakEnabled(long uiTweaks) {
        mUiTweaks |= uiTweaks;
        persistState();
    }

    public void setUiTweakDisabled(long uiTweaks) {
        mUiTweaks &= ~uiTweaks;
        persistState();
    }

    // Listed in display order. The id is what gets persisted, so never change or reuse one.
    private void initColorSchemes() {
        mColorSchemes.add(new ColorScheme(
                8,
                R.string.color_scheme_electric_blue,
                "App.Theme.ElectricBlue.Player",
                "App.Theme.ElectricBlue.Browse",
                "App.Theme.ElectricBlue.Preferences",
                mContext));
        mColorSchemes.add(new ColorScheme(
                2,
                R.string.color_scheme_red,
                "App.Theme.Red.Player",
                "App.Theme.Red.Browse",
                "App.Theme.Red.Preferences",
                mContext));
        mColorSchemes.add(new ColorScheme(
                1,
                R.string.color_scheme_dark_grey,
                "App.Theme.DarkGrey.Player",
                "App.Theme.DarkGrey.Browse",
                "App.Theme.DarkGrey.Preferences",
                mContext));
        mColorSchemes.add(new ColorScheme(
                0,
                R.string.color_scheme_teal,
                null,
                null,
                null,
                mContext));
        mColorSchemes.add(new ColorScheme(
                6,
                R.string.color_scheme_dark_blue,
                "App.Theme.Leanback.Blue.Player",
                "App.Theme.Leanback.Blue.Browse",
                "App.Theme.Leanback.Blue.Preferences",
                mContext));
        mColorSchemes.add(new ColorScheme(
                5,
                R.string.color_scheme_dark_grey_monochrome,
                "App.Theme.DarkGrey2.OLED.Player",
                "App.Theme.DarkGrey2.OLED.Browse",
                "App.Theme.DarkGrey.Preferences",
                mContext));
        mColorSchemes.add(new ColorScheme(
                3,
                R.string.color_scheme_dark_grey_oled,
                "App.Theme.DarkGrey.OLED.Player",
                "App.Theme.DarkGrey.OLED.Browse",
                "App.Theme.DarkGrey.Preferences",
                mContext));
        mColorSchemes.add(new ColorScheme(
                4,
                R.string.color_scheme_teal_oled,
                "App.Theme.Leanback.OLED.Player",
                "App.Theme.Leanback.OLED.Browse",
                null,
                mContext));
        mColorSchemes.add(new ColorScheme(
                7,
                R.string.color_scheme_dark_blue_oled,
                "App.Theme.Leanback.Blue.OLED.Player",
                "App.Theme.Leanback.Blue.OLED.Browse",
                "App.Theme.Leanback.Blue.Preferences",
                mContext));
    }

    private void restoreState() {
        String data = mPrefs.getProfileData(MAIN_UI_DATA);

        String[] split = Helpers.splitData(data);

        //mIsCardAnimatedPreviewsEnabled = Helpers.parseBoolean(split, 0, true);
        mVideoGridScale = Helpers.parseFloat(split, 1, 1.0f); // 4 cards in a row
        mUIScale = Helpers.parseFloat(split, 2, 1.0f);
        mColorSchemeId = Helpers.parseInt(split, 3, 8); // Electric Blue
        mIsCardMultilineTitleEnabled = Helpers.parseBoolean(split, 4, true);
        mChannelCategorySorting = Helpers.parseInt(split, 5, CHANNEL_SORTING_LAST_VIEWED);
        mPlaylistsStyle = Helpers.parseInt(split, 6, PLAYLISTS_STYLE_GRID);
        mCardTitleLinesNum = Helpers.parseInt(split, 7, 1);
        mIsCardTextAutoScrollEnabled = Helpers.parseBoolean(split, 8, true);
        mIsUploadsOldLookEnabled = Helpers.parseBoolean(split, 9, false);
        mIsUploadsAutoLoadEnabled = Helpers.parseBoolean(split, 10, true);
        mCardTextScrollSpeed = Helpers.parseFloat(split, 11, 2);
        mMenuItems = Helpers.parseLong(split, 12, MENU_ITEM_DEFAULT);
        mTopButtons = Helpers.parseInt(split, 13, TOP_BUTTON_DEFAULT);
        // 14
        mThumbQuality = Helpers.parseInt(split, 15, ClickbaitRemover.THUMB_QUALITY_DEFAULT);
        mIsCardMultilineSubtitleEnabled = Helpers.parseBoolean(split, 16, true);
        mMenuItemsOrdered = Helpers.parseLongList(split, 17);
        mIsChannelsFilterEnabled = Helpers.parseBoolean(split, 18, true);
        mIsChannelSearchBarEnabled = Helpers.parseBoolean(split, 19, true);
        mIsPinnedChannelRowsEnabled = Helpers.parseBoolean(split, 20, true);
        mCardPreviewType = Helpers.parseInt(split, 21, CARD_PREVIEW_DISABLED);
        mIsUnlocalizedTitlesEnabled = Helpers.parseBoolean(split, 22, false);
        mUiTweaks = Helpers.parseLong(split, 23, UI_TWEAK_DEFAULT);
        mIsShortsDateEnabled = Helpers.parseBoolean(split, 24, false);
        // 25 - 31: restoreMenus
        // New users get the hybrid skin: an account without settings in an install that was never updated (saved at once below,
        // so an update keeps it). An existing install keeps its look: classic for settings saved before there were skins and for
        // the ones never saved (the defaults of an account that changed none).
        boolean isNewUser = TextUtils.isEmpty(data) && isFirstInstall(mContext);
        mSkinId = Helpers.parseInt(split, 32, isNewUser ? SKIN_HYBRID : SKIN_CLASSIC);
        mSidebarHideAfterDays = Helpers.parseInt(split, 33, UtubotSidebarUsage.DEFAULT_HIDE_AFTER_DAYS);

        int idx = -1;
        for (Long menuItem : MENU_ITEM_DEFAULT_ORDER) {
            idx++;
            if (!mMenuItemsOrdered.contains(menuItem)) {
                if (idx < mMenuItemsOrdered.size()) {
                    mMenuItemsOrdered.add(idx, menuItem);
                } else {
                    mMenuItemsOrdered.add(menuItem);
                }

                boolean isEnabled = (MENU_ITEM_DEFAULT & menuItem) == menuItem;
                if (isEnabled) {
                    mMenuItems |= menuItem;
                }
            }
        }

        for (ContextMenuProvider provider : new ContextMenuManager(mContext).getProviders()) {
            if (!mMenuItemsOrdered.contains(provider.getId())) {
                mMenuItemsOrdered.add(provider.getId());
            }
        }

        updateDefaultValues();

        restoreMenus(split);

        if (isNewUser) {
            mPersistStateInt.post();
        }
    }

    /**
     * Installed and never updated since
     */
    private static boolean isFirstInstall(Context context) {
        try {
            PackageInfo info = context.getPackageManager().getPackageInfo(context.getPackageName(), 0);
            return info.firstInstallTime == info.lastUpdateTime;
        } catch (PackageManager.NameNotFoundException e) {
            return false;
        }
    }

    /**
     * The items of each menu and their order. Saved before each menu had its own: the ones of all of them, as far as the menu
     * has them, in their order. The sidebar one had a fixed order: it keeps it. Not interested is new to Subscriptions: it's off there.
     * The subscription group one was last and off: it's put above the sidebar one and on, once, where it's still like that.
     * Hide was only in Subscriptions: it's new to the other card menus, so it's on there as by default.
     */
    private void restoreMenus(String[] split) {
        List<Long> menuItems = Helpers.parseLongList(split, 25);
        boolean isSubscriptionGroupPlaced = Helpers.parseBoolean(split, 31, false);
        List<ContextMenuProvider> providers = new ContextMenuManager(mContext).getProviders();

        mMenuItemsOrderedByMenu.clear();

        for (int menu = 0; menu < MENU_COUNT; menu++) {
            List<Long> defaultOrder = getDefaultMenuItemsOrder(menu);
            List<Long> order;

            if (menu < menuItems.size()) {
                order = Helpers.parseLongList(split, 26 + menu);
                mMenuItemsByMenu[menu] = menuItems.get(menu);
            } else {
                order = new ArrayList<>(menu == MENU_SIDEBAR ? defaultOrder : mMenuItemsOrdered);
                mMenuItemsByMenu[menu] = menu == MENU_SUBSCRIPTIONS ? mMenuItems & ~MENU_ITEM_NOT_INTERESTED : mMenuItems;
            }

            List<Long> items = new ArrayList<>(defaultOrder);

            for (ContextMenuProvider provider : providers) {
                if (provider.getMenuType() == getProviderMenuType(menu) && !items.contains(provider.getId())) {
                    items.add(provider.getId());
                }
            }

            order.retainAll(items);

            boolean isSubscriptionGroupMoved = !isSubscriptionGroupPlaced && !order.isEmpty()
                    && order.get(order.size() - 1) == MENU_ITEM_SUBSCRIPTION_GROUP
                    && (mMenuItemsByMenu[menu] & MENU_ITEM_SUBSCRIPTION_GROUP) == 0;

            // The ones new to the menu
            int idx = -1;
            for (Long menuItem : defaultOrder) {
                idx++;
                if (!order.contains(menuItem)) {
                    if (idx < order.size()) {
                        order.add(idx, menuItem);
                    } else {
                        order.add(menuItem);
                    }

                    mMenuItemsByMenu[menu] |= getDefaultMenuItems(menu) & menuItem;
                }
            }

            for (Long menuItem : items) {
                if (!order.contains(menuItem)) {
                    order.add(menuItem);
                }
            }

            if (isSubscriptionGroupMoved) {
                order.remove((Long) MENU_ITEM_SUBSCRIPTION_GROUP);
                order.add(order.indexOf(MENU_ITEM_PIN_TO_SIDEBAR), MENU_ITEM_SUBSCRIPTION_GROUP);
                mMenuItemsByMenu[menu] |= MENU_ITEM_SUBSCRIPTION_GROUP;
            }

            mMenuItemsOrderedByMenu.add(order);
            mMenuItemsByMenu[menu] &= getMenuItems(menu);
        }
    }

    /**
     * The items the menu can have, the ones of the providers aside (see ContextMenuManager)
     */
    private static List<Long> getDefaultMenuItemsOrder(int menu) {
        if (menu == MENU_SIDEBAR) {
            return Arrays.asList(SIDEBAR_MENU_DEFAULT_ORDER);
        }

        long menuItems = CARD_MENU_ITEMS;

        switch (menu) {
            case MENU_SUBSCRIPTIONS:
                menuItems |= MENU_ITEM_NOT_INTERESTED;
                break;
            case MENU_HISTORY:
                menuItems |= MENU_ITEM_REMOVE_FROM_HISTORY | MENU_ITEM_CLEAR_HISTORY;
                break;
            case MENU_PLAYLISTS:
                menuItems |= MENU_ITEM_CREATE_PLAYLIST | MENU_ITEM_CREATE_LOCAL_PLAYLIST | MENU_ITEM_RENAME_PLAYLIST
                        | MENU_ITEM_COPY_PLAYLIST_TO_YOUTUBE | MENU_ITEM_PLAYLIST_ORDER;
                break;
            default:
                menuItems |= MENU_ITEM_NOT_INTERESTED | MENU_ITEM_NOT_RECOMMEND_CHANNEL;
                break;
        }

        List<Long> result = new ArrayList<>();

        for (Long menuItem : MENU_ITEM_DEFAULT_ORDER) {
            if ((menuItems & menuItem) == menuItem) {
                result.add(menuItem);
            }
        }

        return result;
    }

    private static long getDefaultMenuItems(int menu) {
        return menu == MENU_SUBSCRIPTIONS ? MENU_ITEM_DEFAULT & ~MENU_ITEM_NOT_INTERESTED : MENU_ITEM_DEFAULT;
    }

    private static int getProviderMenuType(int menu) {
        return menu == MENU_SIDEBAR ? ContextMenuProvider.MENU_TYPE_SECTION : ContextMenuProvider.MENU_TYPE_VIDEO;
    }

    public void persistNow() {
        mPersistStateInt.post();
    }

    private void persistState() {
        onDataChange();
        // Saved right away: a save still pending when the account changes is dropped (see onProfileChanged),
        // so e.g. a color scheme picked just before switching the account was lost
        mPersistStateInt.post();
    }

    private void persistStateInt() {
        List<Long> menuItems = new ArrayList<>();

        for (long items : mMenuItemsByMenu) {
            menuItems.add(items);
        }

        mPrefs.setProfileData(MAIN_UI_DATA, Helpers.mergeData(null,
                mVideoGridScale, mUIScale, mColorSchemeId, mIsCardMultilineTitleEnabled,
                mChannelCategorySorting, mPlaylistsStyle, mCardTitleLinesNum, mIsCardTextAutoScrollEnabled,
                mIsUploadsOldLookEnabled, mIsUploadsAutoLoadEnabled, mCardTextScrollSpeed, mMenuItems, mTopButtons,
                null, mThumbQuality, mIsCardMultilineSubtitleEnabled, Helpers.mergeList(mMenuItemsOrdered),
                mIsChannelsFilterEnabled, mIsChannelSearchBarEnabled, mIsPinnedChannelRowsEnabled, mCardPreviewType,
                mIsUnlocalizedTitlesEnabled, mUiTweaks, mIsShortsDateEnabled, Helpers.mergeList(menuItems),
                Helpers.mergeList(mMenuItemsOrderedByMenu.get(MENU_VIDEOS)),
                Helpers.mergeList(mMenuItemsOrderedByMenu.get(MENU_SUBSCRIPTIONS)),
                Helpers.mergeList(mMenuItemsOrderedByMenu.get(MENU_HISTORY)),
                Helpers.mergeList(mMenuItemsOrderedByMenu.get(MENU_PLAYLISTS)),
                Helpers.mergeList(mMenuItemsOrderedByMenu.get(MENU_SIDEBAR)),
                true, // the subscription group item placed (see restoreMenus)
                mSkinId, mSidebarHideAfterDays));
    }

    public static class ColorScheme {
        public final int id;
        public final int nameResId;
        public final int playerThemeResId;
        public final int browseThemeResId;
        public final int settingsThemeResId;

        public ColorScheme(int id,
                           int nameResId,
                           String playerTheme,
                           String browseTheme,
                           String settingsTheme,
                           Context context) {
            this.id = id;
            this.nameResId = nameResId;
            this.playerThemeResId = Helpers.getResourceId(playerTheme, "style", context);
            this.browseThemeResId = Helpers.getResourceId(browseTheme, "style", context);
            this.settingsThemeResId = Helpers.getResourceId(settingsTheme, "style", context);
        }
    }

    private void updateDefaultValues() {
        // Enable only certain items (not all, like it was)
        if (mMenuItems >>> 30 == 0b1) { // check leftmost bit (old format)
            int bits = 32 - 27;
            mMenuItems = mMenuItems << bits >>> bits; // remove auto enabled bits
        }

        if (mChannelCategorySorting == CHANNEL_SORTING_NAME2) {
            mChannelCategorySorting = CHANNEL_SORTING_NAME;
        }

        if (mChannelCategorySorting == CHANNEL_SORTING_DEFAULT) {
            mChannelCategorySorting = CHANNEL_SORTING_LAST_VIEWED;
        }
    }

    @Override
    public void onProfileChanged() {
        // Already the new account: a pending save would put the old account's values there
        mPersistStateInt.cancel();
        restoreState();
        onDataChange();
    }

    @Override
    public void persistPendingData() {
        mPersistStateInt.flush();
    }

    @Override
    public void onProfileDataSynced(Set<String> keys) {
        if (keys.contains(MAIN_UI_DATA)) {
            onProfileChanged();
        }
    }

    /**
     * The next instance reads the saved values again
     */
    static void resetInstanceForTesting() {
        sInstance = null;
    }
}
