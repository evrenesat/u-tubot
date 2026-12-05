package com.liskovsoft.smartyoutubetv2.common.app.presenters;

import android.app.Activity;

import com.liskovsoft.mediaserviceinterfaces.data.MediaGroup;
import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.BrowseSection;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.SettingsGroup;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.VideoGroup;
import com.liskovsoft.smartyoutubetv2.common.app.models.errors.ErrorFragmentData;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.service.SidebarService;
import com.liskovsoft.smartyoutubetv2.common.app.views.BrowseView;
import com.liskovsoft.smartyoutubetv2.common.prefs.AppPrefs;
import com.liskovsoft.smartyoutubetv2.common.prefs.MainUIData;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotBrowseCache;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotCaptionStore;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotCutNotices;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotDiskCache;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsSection;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotInboxSection;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotLaterSection;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotManager;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotProcessedSection;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotSettings;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotSidebarDwell;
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
import org.robolectric.shadows.ShadowSystemClock;

import java.lang.reflect.Field;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.concurrent.TimeUnit;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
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

    /** Focus on More is not a request to show the hidden sections: it changes nothing, however often it is reported */
    @Test
    public void focusOnMoreDoesNotExpand() throws Exception {
        useAllSectionsSince(NOW - 30 * DAY);
        mPresenter.updateSections();
        int shownBefore = mView.rail.size();
        int updatesBefore = mView.sidebarUpdates;

        mPresenter.onSectionFocused(UtubotSidebarUsage.MORE_ID);

        assertEquals(shownBefore, mView.rail.size());
        assertFalse(mView.rail.contains(UtubotSidebarUsage.LESS_ID));
        assertEquals(updatesBefore, mView.sidebarUpdates);
    }

    /** OK on More and on Less updates the rail in one step, without a full rebuild or a content reload */
    @Test
    public void moreAndLessUpdateTheRailInOneStep() throws Exception {
        useAllSectionsSince(NOW - 30 * DAY);
        mPresenter.updateSections();
        int removeAllBefore = mView.removeAllCalls;
        int selectBefore = mView.selectCalls;

        mPresenter.toggleSidebarExpansion();
        mPresenter.toggleSidebarExpansion();

        assertEquals(removeAllBefore, mView.removeAllCalls);
        assertEquals(selectBefore, mView.selectCalls);
        assertEquals(2, mView.sidebarUpdates);
    }

    /** Leaving the expanded rail on Back or by focus: the hidden sections collapse with the rail's own update, not a rebuild */
    @Test
    public void leavingTheRailCollapsesOnTheRailPathWithoutReloadingContent() throws Exception {
        useAllSectionsSince(NOW - 30 * DAY);
        mPresenter.updateSections();
        mPresenter.toggleSidebarExpansion();
        int removeAllBefore = mView.removeAllCalls;
        int selectBefore = mView.selectCalls;

        assertTrue(mPresenter.collapseSidebar());

        assertFalse(mView.rail.contains(UtubotFilmsSection.ID));
        assertTrue(mView.rail.contains(UtubotSidebarUsage.MORE_ID));
        assertEquals(removeAllBefore, mView.removeAllCalls);
        assertEquals(selectBefore, mView.selectCalls);
    }

    /** The classic browse screen has no More item: every section stays in its list, nothing is hidden by use */
    @Test
    public void classicBrowseScreenHidesNothing() throws Exception {
        mView.hides = false;
        useAllSectionsSince(NOW - 365 * DAY);
        mPresenter.updateSections();

        assertFalse(mView.rail.contains(UtubotSidebarUsage.MORE_ID));
        assertTrue(mView.rail.contains(UtubotFilmsSection.ID));
        assertTrue(mView.rail.contains(UtubotLaterSection.ID));
        assertTrue(mView.rail.contains(MediaGroup.TYPE_HISTORY));
    }

    /** Moving onto More cancels the timer of the section left behind: it never counts as used */
    @Test
    public void movingOntoMoreCancelsTheUseOfThePreviousSection() throws Exception {
        useAllSectionsSince(NOW - 30 * DAY);
        mPresenter.updateSections();
        mPresenter.onSectionFocused(MediaGroup.TYPE_HISTORY);
        mPresenter.onSectionFocused(UtubotSidebarUsage.MORE_ID);
        UtubotSidebarUsageStore store = UtubotSidebarUsageStore.instance(mView);
        long before = store.getUsage(MediaGroup.TYPE_HISTORY).lastUsedMs;

        advanceClock(UtubotSidebarDwell.FOCUS_DWELL_MS + 1);

        assertEquals(before, store.getUsage(MediaGroup.TYPE_HISTORY).lastUsedMs);
    }

    /** The 2 s rule the presenter uses: a section resting for 2 s counts, one left at 1.9 s does not */
    @Test
    public void aFocusCountsAfterTwoSecondsThroughThePresenter() throws Exception {
        useAllSectionsSince(NOW - 30 * DAY);
        mPresenter.updateSections();
        mPresenter.onSectionFocused(MediaGroup.TYPE_HOME); // the start section's own focus takes the start dwell
        UtubotSidebarUsageStore store = UtubotSidebarUsageStore.instance(mView);
        long before = store.getUsage(MediaGroup.TYPE_HISTORY).lastUsedMs;

        mPresenter.onSectionFocused(MediaGroup.TYPE_HISTORY);
        advanceClock(UtubotSidebarDwell.FOCUS_DWELL_MS - 100);
        assertEquals(before, store.getUsage(MediaGroup.TYPE_HISTORY).lastUsedMs);

        advanceClock(200);
        assertTrue(store.getUsage(MediaGroup.TYPE_HISTORY).lastUsedMs > before);
    }

    /** The 30 s rule for the section selected by itself at start: it doesn't count after 2 s, but does after 30 s */
    @Test
    public void theStartSectionCountsAfterThirtySecondsThroughThePresenter() throws Exception {
        useAllSectionsSince(NOW - 30 * DAY);
        mPresenter.updateSections();
        UtubotSidebarUsageStore store = UtubotSidebarUsageStore.instance(mView);
        long before = store.getUsage(MediaGroup.TYPE_HOME).lastUsedMs;

        mPresenter.onSectionFocused(MediaGroup.TYPE_HOME);
        advanceClock(UtubotSidebarDwell.FOCUS_DWELL_MS + 100);
        assertEquals(before, store.getUsage(MediaGroup.TYPE_HOME).lastUsedMs);

        advanceClock(UtubotSidebarDwell.START_DWELL_MS);
        assertTrue(store.getUsage(MediaGroup.TYPE_HOME).lastUsedMs > before);
    }

    /** Cold start asked for Films (or a launcher shortcut opened it): the rail shows it and the selection lands on it */
    @Test
    public void theRequestedStartSectionIsNeverHidden() throws Exception {
        useAllSectionsSince(NOW - 365 * DAY);
        mPresenter.updateSections();
        assertFalse(mView.rail.contains(UtubotFilmsSection.ID));

        mPresenter.selectSection(UtubotFilmsSection.ID);

        assertTrue(mView.rail.contains(UtubotFilmsSection.ID));
        assertEquals(UtubotFilmsSection.ID, railEntry(mView.selected));
    }

    /** The configured boot section is never hidden, even when it is unused for months */
    @Test
    public void theConfiguredBootSectionIsNeverHidden() throws Exception {
        useAllSectionsSince(NOW - 365 * DAY);
        SidebarService.instance(mView).setBootSectionId(MediaGroup.TYPE_HISTORY);
        mPresenter.updateSections();

        assertTrue(mView.rail.contains(MediaGroup.TYPE_HISTORY));
    }

    @Test
    public void okOnMoreExpandsAndOkOnLessCollapses() throws Exception {
        useAllSectionsSince(NOW - 30 * DAY);
        mPresenter.updateSections();
        int collapsedSize = mView.rail.size();

        mPresenter.toggleSidebarExpansion();
        assertTrue(mView.rail.contains(UtubotFilmsSection.ID));
        assertTrue(mView.rail.contains(UtubotSidebarUsage.LESS_ID));

        mPresenter.toggleSidebarExpansion();
        assertEquals(collapsedSize, mView.rail.size());
        assertTrue(mView.rail.contains(UtubotSidebarUsage.MORE_ID));
    }

    @Test
    public void leavingTheRailCollapsesTheHiddenSections() throws Exception {
        useAllSectionsSince(NOW - 30 * DAY);
        mPresenter.updateSections();
        mPresenter.toggleSidebarExpansion();

        assertTrue(mPresenter.collapseSidebar());
        assertFalse(mView.rail.contains(UtubotFilmsSection.ID));
        assertFalse(mPresenter.collapseSidebar());
    }

    /** Feature Off: the rail is the default list, names and order, with no More item */
    @Test
    public void featureOffShowsTheSameEntriesAsBefore() throws Exception {
        MainUIData.instance(mView).setSidebarHideAfterDays(0);
        useAllSectionsSince(NOW - 365 * DAY);
        mPresenter.updateSections();

        List<String> titles = new ArrayList<>();
        for (Integer id : mView.rail) {
            titles.add(mView.titles.get(id));
        }

        assertEquals(OFF_TITLES, titles);
        assertFalse(mView.rail.contains(UtubotSidebarUsage.MORE_ID));
    }

    /**
     * Settings and Search used most recently don't take the three recent slots: Home, Shorts and Subscriptions, used 20 to 22 days
     * ago (distinct times), are the three most recent other sections and stay visible; the rest, used 30 days ago, are hidden
     */
    @Test
    public void pinnedSectionsDoNotTakeTheRecentSlots() throws Exception {
        useAllSectionsSince(NOW - 30 * DAY);
        UtubotSidebarUsageStore store = UtubotSidebarUsageStore.instance(mView);
        store.recordUse(MediaGroup.TYPE_HOME, NOW - 20 * DAY - 1);
        store.recordUse(MediaGroup.TYPE_SHORTS, NOW - 21 * DAY - 2);
        store.recordUse(MediaGroup.TYPE_SUBSCRIPTIONS, NOW - 22 * DAY - 3);
        store.recordUse(MediaGroup.TYPE_SETTINGS, NOW - 1);
        store.recordUse(MediaGroup.TYPE_SEARCH, NOW);
        mPresenter.updateSections();

        assertTrue(mView.rail.contains(MediaGroup.TYPE_HOME));
        assertTrue(mView.rail.contains(MediaGroup.TYPE_SHORTS));
        assertTrue(mView.rail.contains(MediaGroup.TYPE_SUBSCRIPTIONS));
        assertTrue(mView.rail.contains(MediaGroup.TYPE_SETTINGS));
        assertFalse(mView.rail.contains(MediaGroup.TYPE_HISTORY));
    }

    /** Every section was last used at the given time, Home and the first ones last of all, so the lists are easy to predict */
    private void useAllSectionsSince(long lastUsedMs) throws Exception {
        UtubotSidebarUsageStore store = UtubotSidebarUsageStore.instance(mView);
        store.reset();
        for (BrowseSection section : sections()) {
            store.recordUse(section.getId(), lastUsedMs);
        }
    }

    /** Moves the wall clock the dwell reads and the main looper that runs the delayed use check, together */
    private static void advanceClock(long ms) {
        ShadowSystemClock.setCurrentTimeMillis(System.currentTimeMillis() + ms);
        ShadowLooper.idleMainLooper(ms, TimeUnit.MILLISECONDS);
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
        boolean hides = true;
        int removeAllCalls;
        int sidebarUpdates;
        int selectCalls;
        private boolean lastProgress;

        @Override
        public boolean canHideSections() {
            return hides;
        }

        @Override
        public void updateSidebarSections(List<BrowseSection> sections) {
            sidebarUpdates++;
            rail.clear();
            for (BrowseSection section : sections) {
                titles.put(section.getId(), section.getTitle());
                rail.add(section.getId());
            }
        }

        @Override
        public void addSection(int index, BrowseSection section) {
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
            rail.remove(Integer.valueOf(section.getId()));
        }

        @Override
        public void removeAllSections() {
            removeAllCalls++;
            rail.clear();
        }

        @Override
        public void selectSection(int index, boolean focusOnContent) {
            selectCalls++;
            selected = index;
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
