package com.liskovsoft.smartyoutubetv2.common.app.presenters;

import android.app.Activity;

import com.liskovsoft.mediaserviceinterfaces.data.MediaGroup;
import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.BrowseSection;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.base.BasePresenter;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.service.SidebarService;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.SettingsGroup;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.VideoGroup;
import com.liskovsoft.smartyoutubetv2.common.app.models.errors.ErrorFragmentData;

import com.liskovsoft.smartyoutubetv2.common.app.views.BrowseView;
import com.liskovsoft.smartyoutubetv2.common.prefs.AppPrefs;
import com.liskovsoft.smartyoutubetv2.common.prefs.MainUIData;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotBrowseCache;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotCaptionStore;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotCutNotices;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotDiskCache;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotInboxSection;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotLaterSection;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotManager;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotProcessedSection;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotSettings;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsSection;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotSidebarUsage;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotSidebarUsageStore;

import org.junit.After;
import org.junit.Assume;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;
import org.robolectric.shadows.ShadowLooper;

import java.lang.reflect.Field;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.concurrent.TimeUnit;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

/**
 * The sidebar's rail as the view shows it (UTB-859): the entries with the feature Off, the More item, the index of a section in the
 * list shown, and the focus rules (More and Less toggle on OK only, leaving the rail collapses).
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class BrowsePresenterSidebarTest {
    private static final long DAY = UtubotSidebarUsage.DAY_MS;
    private static final long NOW = System.currentTimeMillis();
    private static final List<String> OFF_TITLES = Arrays.asList(
            "Home", "Shorts", "Kids", "Sports", "LIVE", "Gaming", "News", "Music", "Channels", "Subscriptions", "History",
            "Watch later", "Notifications", "Playlists", "My videos", "Processed", "Inbox", "Later", "Films", "Settings");

    private FakeBrowseView mView;
    private BrowsePresenter mPresenter;
    private long mClockMs;

    @Before
    public void setUp() throws Exception {
        Assume.assumeTrue(UtubotSettings.isBuiltIn());
        BrowsePresenter.unhold();
        resetUtubotSingletons();
        mView = Robolectric.buildActivity(FakeBrowseView.class).setup().get();
        UtubotSettings settings = UtubotSettings.instance(mView);
        settings.setUrl("http://127.0.0.1:9");
        settings.setToken("test-token");
        AppPrefs.instance(mView).setSidebarData("");
        SidebarService sidebar = SidebarService.instance(mView);
        sidebar.onProfileChanged();
        sidebar.enableSection(UtubotProcessedSection.ID, true);
        sidebar.enableSection(UtubotLaterSection.ID, true);
        UtubotSidebarUsageStore.instance(mView).reset();
        MainUIData.instance(mView).setSidebarHideAfterDays(UtubotSidebarUsage.DEFAULT_HIDE_AFTER_DAYS);
        mPresenter = BrowsePresenter.instance(mView);
        mPresenter.setView(mView);
        mClockMs = NOW;
        mPresenter.setSidebarClockForTest(() -> mClockMs);
        mPresenter.onViewInitialized();
        UtubotBrowseCache.instance(mView).invalidate();
    }

    @After
    public void tearDown() throws Exception {
        UtubotSettings settings = UtubotSettings.instance(mView);
        settings.setUrl("");
        settings.setToken("");
        MainUIData.instance(mView).setSidebarHideAfterDays(UtubotSidebarUsage.DEFAULT_HIDE_AFTER_DAYS);
        UtubotSidebarUsageStore.instance(mView).reset();
        UtubotBrowseCache.instance(mView).invalidate();
        BrowsePresenter.unhold();
        resetUtubotSingletons();
    }

    /** The reviewer's reproducer: with the Later section open the rail was [..., More] and the presenter asked for an index past it */
    @Test
    public void theOpenSectionStaysSelectedWhileOthersAreHidden() throws Exception {
        useAllSectionsSince(NOW - 30 * DAY);
        mPresenter.onSectionFocused(UtubotLaterSection.ID);
        mPresenter.updateSections();

        assertEquals(UtubotLaterSection.ID, railEntry(mView.selected));
    }

    @Test
    public void selectingASectionOpenedFromElsewhereShowsItInTheList() throws Exception {
        useAllSectionsSince(NOW - 30 * DAY);
        mPresenter.updateSections();
        assertFalse(mView.rail.contains(UtubotFilmsSection.ID));

        mPresenter.selectSection(UtubotFilmsSection.ID);

        assertTrue(mView.rail.contains(UtubotFilmsSection.ID));
        assertEquals(UtubotFilmsSection.ID, railEntry(mView.selected));
    }

    @Test
    public void focusOnMoreDoesNotExpand() throws Exception {
        useAllSectionsSince(NOW - 30 * DAY);
        mPresenter.updateSections();
        int shownBefore = mView.rail.size();

        mPresenter.onSectionFocused(UtubotSidebarUsage.MORE_ID);

        assertEquals(shownBefore, mView.rail.size());
        assertFalse(mView.rail.contains(UtubotSidebarUsage.LESS_ID));
    }

    /** The focus on More is reported once and must not toggle: a second report used to expand and collapse it again */
    @Test
    public void aSingleFocusReportOnMoreLeavesTheRailAsItWas() throws Exception {
        useAllSectionsSince(NOW - 30 * DAY);
        mPresenter.updateSections();
        int shownBefore = mView.rail.size();

        mPresenter.onSectionFocused(UtubotSidebarUsage.MORE_ID);

        assertEquals(shownBefore, mView.rail.size());
        assertTrue(mView.rail.contains(UtubotSidebarUsage.MORE_ID));
        assertFalse(mView.rail.contains(UtubotFilmsSection.ID));
    }

    /** Leaving the expanded rail through the presenter's rail path (as ModernBrowseFragment.onFocusLeft does) collapses it */
    @Test
    public void leavingTheExpandedRailThroughTheRailPathCollapsesIt() throws Exception {
        useAllSectionsSince(NOW - 30 * DAY);
        mPresenter.onSectionFocused(UtubotLaterSection.ID);
        mPresenter.updateSections();
        mPresenter.toggleSidebarExpansion();
        assertTrue(mView.rail.contains(UtubotFilmsSection.ID));

        mPresenter.onSectionFocused(UtubotSidebarUsage.LESS_ID);
        mPresenter.collapseSidebar();

        assertFalse(mView.rail.contains(UtubotFilmsSection.ID));
        assertTrue(mView.rail.contains(UtubotLaterSection.ID));
        assertTrue(mView.rail.contains(UtubotSidebarUsage.MORE_ID));
    }

    /** A focus resting on the rail item for any time counts nothing: only entering the section's content does (UTB-1035) */
    @Test
    public void aRailFocusResting() throws Exception {
        useAllSectionsSince(NOW - 30 * DAY);
        UtubotSidebarUsageStore store = UtubotSidebarUsageStore.instance(mView);
        long before = store.getUsage(UtubotFilmsSection.ID).lastUsedMs;

        mPresenter.onSectionFocused(UtubotFilmsSection.ID);
        mClockMs = NOW + 60_000;

        assertEquals(before, store.getUsage(UtubotFilmsSection.ID).lastUsedMs);
    }

    /** The focus moving from the rail into the section's content is a real entry: it counts at once */
    @Test
    public void enteringTheContentCountsTheSection() throws Exception {
        useAllSectionsSince(NOW - 30 * DAY);
        UtubotSidebarUsageStore store = UtubotSidebarUsageStore.instance(mView);
        mPresenter.onSectionFocused(UtubotFilmsSection.ID);
        int countBefore = store.getUsage(UtubotFilmsSection.ID).count;

        mClockMs = NOW + 500;
        mPresenter.onSidebarSectionEntered(UtubotFilmsSection.ID);

        assertEquals(NOW + 500, store.getUsage(UtubotFilmsSection.ID).lastUsedMs);
        assertEquals(countBefore + 1, store.getUsage(UtubotFilmsSection.ID).count);
    }

    /** OK on a section opens it: that counts too, even when the focus did not rest on it */
    @Test
    public void okOnASectionCountsIt() throws Exception {
        useAllSectionsSince(NOW - 30 * DAY);
        UtubotSidebarUsageStore store = UtubotSidebarUsageStore.instance(mView);

        mClockMs = NOW + 700;
        mPresenter.onSidebarSectionEntered(UtubotFilmsSection.ID);

        assertEquals(NOW + 700, store.getUsage(UtubotFilmsSection.ID).lastUsedMs);
    }

    /** More and Less never count as a section, even when OK is pressed on them */
    @Test
    public void okOnMoreOrLessCountsNothing() throws Exception {
        useAllSectionsSince(NOW - 30 * DAY);
        UtubotSidebarUsageStore store = UtubotSidebarUsageStore.instance(mView);

        mPresenter.onSidebarSectionEntered(UtubotSidebarUsage.MORE_ID);
        mPresenter.onSidebarSectionEntered(UtubotSidebarUsage.LESS_ID);

        assertNull(store.getUsage(UtubotSidebarUsage.MORE_ID));
        assertNull(store.getUsage(UtubotSidebarUsage.LESS_ID));
    }

    /** The section the screen opens by itself is not used until the viewer enters it, however long it stays selected */
    @Test
    public void theStartSectionDoesNotCountUntilEntered() throws Exception {
        useAllSectionsSince(NOW - 30 * DAY);
        UtubotSidebarUsageStore store = UtubotSidebarUsageStore.instance(mView);
        setPresenterView(null);
        mPresenter.selectSection(UtubotFilmsSection.ID);
        setPresenterView(mView);
        mView.rail.clear();
        mPresenter.onViewInitialized();
        mPresenter.onSectionFocused(UtubotFilmsSection.ID); // the fragment reports the section it selected by itself
        long before = store.getUsage(UtubotFilmsSection.ID).lastUsedMs;

        mClockMs = NOW + 60_000;
        assertEquals(before, store.getUsage(UtubotFilmsSection.ID).lastUsedMs);

        mPresenter.onSidebarSectionEntered(UtubotFilmsSection.ID);
        assertEquals(NOW + 60_000, store.getUsage(UtubotFilmsSection.ID).lastUsedMs);
    }

    /** The screen's own selection of a section at start counts nothing when the screen opens, not even at once */
    @Test
    public void theScreenSelectingItsStartSectionCountsNothing() throws Exception {
        useAllSectionsSince(NOW - 30 * DAY);
        UtubotSidebarUsageStore store = UtubotSidebarUsageStore.instance(mView);
        long before = store.getUsage(MediaGroup.TYPE_HOME).lastUsedMs;

        mPresenter.updateSections();
        mPresenter.onSectionFocused(MediaGroup.TYPE_HOME);

        assertEquals(before, store.getUsage(MediaGroup.TYPE_HOME).lastUsedMs);
    }

    /**
     * Settings and Search used milliseconds ago take no recent slot: Subscriptions, the third most recent other section (20 days
     * ago), stays visible and History, older, is hidden. A pinned id in a slot would push Subscriptions out.
     */
    @Test
    public void pinnedSectionsUsedMomentsAgoDoNotPushOutTheRecentOnes() throws Exception {
        useAllSectionsSince(NOW - 30 * DAY);
        UtubotSidebarUsageStore store = UtubotSidebarUsageStore.instance(mView);
        store.recordUse(MediaGroup.TYPE_SHORTS, NOW - 2 * DAY);
        store.recordUse(MediaGroup.TYPE_NOTIFICATIONS, NOW - 3 * DAY);
        store.recordUse(MediaGroup.TYPE_SUBSCRIPTIONS, NOW - 20 * DAY);
        store.recordUse(MediaGroup.TYPE_HISTORY, NOW - 21 * DAY);
        store.recordUse(MediaGroup.TYPE_SETTINGS, NOW - 2);
        store.recordUse(MediaGroup.TYPE_SEARCH, NOW - 1);
        mPresenter.updateSections();

        assertTrue(mView.rail.toString(), mView.rail.contains(MediaGroup.TYPE_SUBSCRIPTIONS));
        assertFalse(mView.rail.toString(), mView.rail.contains(MediaGroup.TYPE_HISTORY));
    }

    /** The reviewer's cold start: Films was asked for before the screen existed (no view yet), and it must open, not Home */
    @Test
    public void aRequestedStartSectionIsNeverHidden() throws Exception {
        useAllSectionsSince(NOW - 30 * DAY);
        UtubotSidebarUsageStore.instance(mView).recordUse(UtubotFilmsSection.ID, NOW - 90 * DAY);
        setPresenterView(null);
        mPresenter.selectSection(UtubotFilmsSection.ID);
        setPresenterView(mView);
        mView.rail.clear();
        mPresenter.onViewInitialized();

        assertTrue(mView.rail.contains(UtubotFilmsSection.ID));
        assertEquals(UtubotFilmsSection.ID, railEntry(mView.selected));
    }

    /** The section the viewer configured to boot to is never hidden, however unused */
    @Test
    public void theConfiguredBootSectionIsNeverHidden() throws Exception {
        useAllSectionsSince(NOW - 30 * DAY);
        UtubotSidebarUsageStore.instance(mView).recordUse(MediaGroup.TYPE_HISTORY, NOW - 90 * DAY);
        SidebarService.instance(mView).setBootSectionId(MediaGroup.TYPE_HISTORY);
        mPresenter.updateSections();

        assertTrue(mView.rail.contains(MediaGroup.TYPE_HISTORY));
    }

    /** The rail's entries in the order the view received them: a rebuild must never drop the focused item before its replacement is in */
    @Test
    public void moreIsAddedBeforeTheStaleOneIsRemoved() throws Exception {
        useAllSectionsSince(NOW - 30 * DAY);
        mPresenter.updateSections();
        mView.events.clear();
        mView.clearCalls = 0;

        mPresenter.toggleSidebarExpansion();

        int lessAdded = mView.events.indexOf("add " + UtubotSidebarUsage.LESS_ID);
        int moreRemoved = mView.events.indexOf("remove " + UtubotSidebarUsage.MORE_ID);
        assertTrue(mView.events.toString(), lessAdded != -1 && moreRemoved != -1);
        assertTrue(mView.events.toString(), lessAdded < moreRemoved);
        assertEquals(0, mView.clearCalls);
    }

    /** OK on More and on Less toggles the expansion in the presenter, and both collapse back on Back */
    @Test
    public void okOnMoreAndLessTogglesAndBackCollapses() throws Exception {
        useAllSectionsSince(NOW - 30 * DAY);
        mPresenter.updateSections();
        assertFalse(mView.rail.contains(UtubotFilmsSection.ID));

        mPresenter.toggleSidebarExpansion();
        assertTrue(mView.rail.contains(UtubotFilmsSection.ID));
        assertTrue(mView.rail.contains(UtubotSidebarUsage.LESS_ID));

        mPresenter.toggleSidebarExpansion();
        assertFalse(mView.rail.contains(UtubotFilmsSection.ID));
        assertTrue(mView.rail.contains(UtubotSidebarUsage.MORE_ID));

        mPresenter.toggleSidebarExpansion();
        assertTrue(mPresenter.collapseSidebar());
        assertFalse(mView.rail.contains(UtubotFilmsSection.ID));
        assertFalse("nothing to collapse once collapsed", mPresenter.collapseSidebar());
    }

    /** The content focus collapses an expanded rail (the modern skin's Back and leaving the rail reach it the same way) */
    @Test
    public void contentFocusCollapsesTheExpandedRail() throws Exception {
        useAllSectionsSince(NOW - 30 * DAY);
        mPresenter.updateSections();
        mPresenter.toggleSidebarExpansion();
        assertTrue(mView.rail.contains(UtubotFilmsSection.ID));

        mPresenter.collapseSidebar();

        assertFalse(mView.rail.contains(UtubotFilmsSection.ID));
    }

    /** Focus on More or the account item resting counts nothing for the section left behind (UTB-1035) */
    @Test
    public void focusOnMoreOrTheAccountItemCountsNothing() throws Exception {
        useAllSectionsSince(NOW - 30 * DAY);
        UtubotSidebarUsageStore store = UtubotSidebarUsageStore.instance(mView);
        mPresenter.updateSections();
        long before = store.getUsage(UtubotFilmsSection.ID).lastUsedMs;

        mPresenter.onSectionFocused(UtubotFilmsSection.ID);
        mPresenter.onSectionFocused(UtubotSidebarUsage.MORE_ID);
        mClockMs = NOW + 60_000;

        assertEquals(before, store.getUsage(UtubotFilmsSection.ID).lastUsedMs);
        assertEquals(NOW - 30 * DAY, store.getUsage(UtubotLaterSection.ID).lastUsedMs);
    }

    /** The periods offered: 1, 2, 3, 7, 14, 30 and 60 days, and Off; a stored choice of an earlier version stays valid */
    @Test
    public void theHideAfterDaysChoicesAreOneToSixtyDaysAndOff() {
        assertEquals(Arrays.asList(0, 1, 2, 3, 7, 14, 30, 60), toList(UtubotSidebarUsage.HIDE_AFTER_DAYS_CHOICES));
    }

    private static List<Integer> toList(int[] values) {
        List<Integer> list = new ArrayList<>();
        for (int value : values) {
            list.add(value);
        }
        return list;
    }

    /** The classic skin shows every section: nothing is hidden, More is never added, and nothing is collapsed (UTB-859) */
    @Test
    public void theClassicSkinShowsEverySectionAndNoMore() throws Exception {
        mView.modern = false;
        useAllSectionsSince(NOW - 30 * DAY);
        mPresenter.updateSections();

        assertTrue(mView.rail.contains(UtubotFilmsSection.ID));
        assertTrue(mView.rail.contains(UtubotLaterSection.ID));
        assertFalse(mView.rail.contains(UtubotSidebarUsage.MORE_ID));
    }

    /** Every section was last used at the given time, Home and the first ones last of all, so the lists are easy to predict */
    private void useAllSectionsSince(long lastUsedMs) throws Exception {
        UtubotSidebarUsageStore store = UtubotSidebarUsageStore.instance(mView);
        store.reset();
        for (BrowseSection section : sections()) {
            store.recordUse(section.getId(), lastUsedMs);
        }
    }

    /** More and Less change the rail in place: nothing is cleared and the open section is not selected again (no content reload) */
    @Test
    public void moreAndLessUpdateTheRailWithoutReloadingTheOpenSection() throws Exception {
        useAllSectionsSince(NOW - 30 * DAY);
        mPresenter.onSectionFocused(UtubotLaterSection.ID);
        mPresenter.updateSections();
        mView.clearCalls = 0;
        mView.selectCalls = 0;

        mPresenter.toggleSidebarExpansion();
        assertEquals(0, mView.clearCalls);
        assertEquals(0, mView.selectCalls);

        mPresenter.collapseSidebar();
        assertEquals(0, mView.clearCalls);
        assertEquals(0, mView.selectCalls);
        assertTrue(mView.rail.contains(UtubotLaterSection.ID));
    }

    private void setPresenterView(BrowseView view) throws Exception {
        Field field = BasePresenter.class.getDeclaredField("mView");
        field.setAccessible(true);
        field.set(mPresenter, new java.lang.ref.WeakReference<>(view));
    }

    private int railEntry(int index) {
        return index >= 0 && index < mView.rail.size() ? mView.rail.get(index) : -100;
    }

    private List<BrowseSection> sections() throws Exception {
        Field field = BrowsePresenter.class.getDeclaredField("mSections");
        field.setAccessible(true);
        return (List<BrowseSection>) field.get(mPresenter);
    }

    private static void resetUtubotSingletons() throws Exception {
        setStatic(UtubotSettings.class, "sInstance", null);
        setStatic(UtubotManager.class, "sInstance", null);
        setStatic(UtubotBrowseCache.class, "sInstance", null);
        setStatic(UtubotDiskCache.class, "sInstance", null);
        setStatic(UtubotCutNotices.class, "sInstance", null);
        setStatic(UtubotCaptionStore.class, "sInstance", null);
    }

    private static void setStatic(Class<?> type, String name, Object value) throws Exception {
        Field field = type.getDeclaredField(name);
        field.setAccessible(true);
        field.set(null, value);
    }

    public static class FakeBrowseView extends Activity implements BrowseView {
        final List<Integer> rail = new ArrayList<>();
        final java.util.Map<Integer, String> titles = new java.util.HashMap<>();
        int selected = -1;
        int selectCalls;
        int clearCalls;
        boolean modern = true;
        final List<String> events = new ArrayList<>();
        private boolean lastProgress;

        @Override
        public boolean hidesUnusedSections() {
            return modern;
        }

        @Override
        public void addSection(int index, BrowseSection section) {
            events.add("add " + section.getId());
            rail.remove(Integer.valueOf(section.getId()));
            titles.put(section.getId(), section.getTitle());
            if (index < 0 || index > rail.size()) {
                rail.add(section.getId());
            } else {
                rail.add(index, section.getId());
            }
        }

        @Override
        public void removeSection(BrowseSection section) {
            events.add("remove " + section.getId());
            rail.remove(Integer.valueOf(section.getId()));
        }

        @Override
        public void removeAllSections() {
            rail.clear();
            clearCalls++;
        }

        @Override
        public void selectSection(int index, boolean focusOnContent) {
            selected = index;
            selectCalls++;
        }

        @Override
        public void updateSection(VideoGroup group) {
        }

        @Override
        public void updateSection(SettingsGroup group) {
        }

        @Override
        public void clearSection(BrowseSection section) {
        }

        @Override
        public void selectSectionItem(int index) {
        }

        @Override
        public void selectSectionItem(Video item) {
        }

        @Override
        public void showError(ErrorFragmentData data) {
        }

        @Override
        public void showProgressBar(boolean show) {
            lastProgress = show;
        }

        @Override
        public void showRefreshing(boolean show) {
        }

        @Override
        public boolean isProgressBarShowing() {
            return lastProgress;
        }

        @Override
        public void focusOnContent() {
        }

        @Override
        public boolean isEmpty() {
            return rail.isEmpty();
        }

        @Override
        public void updateBadge() {
        }

        @Override
        public void updateSectionTitle(int sectionId, String title) {
        }
    }
}
