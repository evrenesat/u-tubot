package com.liskovsoft.smartyoutubetv2.common.app.presenters;

import android.app.Activity;

import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.BrowseSection;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.SettingsGroup;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.VideoGroup;
import com.liskovsoft.smartyoutubetv2.common.app.models.errors.ErrorFragmentData;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.service.SidebarService;
import com.liskovsoft.smartyoutubetv2.common.app.views.BrowseView;
import com.liskovsoft.smartyoutubetv2.common.prefs.AppPrefs;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotBrowseCache;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotCaptionStore;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotCutNotices;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotDiskCache;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotManager;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.ResultsFeed;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.ShelfGroup;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.ShelfList;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.ShelfState;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.ShelfVideo;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotResultsSection;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotSettings;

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
import java.util.Collections;
import java.util.List;
import java.util.Map;

import io.reactivex.Observable;
import io.reactivex.subjects.PublishSubject;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertTrue;

/**
 * The merged Results section's shelf part (UTB-1083): the rail's default section and the shelf's videos as tiles in the grid.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class BrowsePresenterResultsLaterTest {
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
        resetSidebar();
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
        UtubotBrowseCache.instance(mView).invalidate();
        BrowsePresenter.unhold();
        resetUtubotSingletons();
    }

    @Test
    public void theRailHasTheResultsSectionByDefault() throws Exception {
        assertNotNull(sectionOf(UtubotResultsSection.ID));
    }

    @Test
    public void focusingTheResultsSectionShowsTheShelvesVideosAsTiles() throws Exception {
        PublishSubject feed = PublishSubject.create();
        putResultsMapping(feed);

        mPresenter.onSectionFocused(UtubotResultsSection.ID);
        feed.onNext(feed(list()));
        ShadowLooper.idleMainLooper();

        VideoGroup group = mView.lastGroupOf(UtubotResultsSection.ID);
        assertNotNull(group);
        assertEquals(mView.getString(R.string.utubot_results_title), group.getTitle());
        assertEquals(2, group.getVideos().size());
        assertEquals("waiting-1", group.getVideos().get(0).videoId);
        assertEquals(ShelfState.WAITING, group.getVideos().get(0).shelfState);
        assertEquals("processing-1", group.getVideos().get(1).videoId);
        assertEquals(ShelfState.PROCESSING, group.getVideos().get(1).shelfState);
    }

    private void resetSidebar() {
        AppPrefs.instance(mView).setSidebarData("");
        SidebarService sidebar = SidebarService.instance(mView);
        sidebar.onProfileChanged();
        sidebar.enableSection(UtubotResultsSection.ID, true);
    }

    private BrowseSection sectionOf(int sectionId) throws Exception {
        Field field = BrowsePresenter.class.getDeclaredField("mSections");
        field.setAccessible(true);
        List<BrowseSection> sections = (List<BrowseSection>) field.get(mPresenter);

        for (BrowseSection section : sections) {
            if (section.getId() == sectionId) {
                return section;
            }
        }

        return null;
    }

    private void putResultsMapping(Observable<?> observable) throws Exception {
        Field field = BrowsePresenter.class.getDeclaredField("mResultsMapping");
        field.setAccessible(true);
        Map<Integer, Observable<?>> map = (Map<Integer, Observable<?>>) field.get(mPresenter);
        map.put(UtubotResultsSection.ID, observable);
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

    private static ResultsFeed feed(ShelfList shelf) {
        ResultsFeed feed = new ResultsFeed();
        feed.shelf = shelf;
        return feed;
    }

    private static ShelfList list() {
        ShelfList list = new ShelfList();
        list.groups = new ArrayList<>();

        for (String[] pair : new String[][] {{ShelfState.WAITING, "waiting-1"}, {ShelfState.PROCESSING, "processing-1"}}) {
            ShelfGroup group = new ShelfGroup();
            group.state = pair[0];
            ShelfVideo video = new ShelfVideo();
            video.videoId = pair[1];
            video.state = pair[0];
            group.videos = Collections.singletonList(video);
            list.groups.add(group);
        }

        return list;
    }

    public static class FakeBrowseView extends Activity implements BrowseView {
        private final List<VideoGroup> mUpdates = new ArrayList<>();
        private boolean lastProgress;

        @Override
        public void addSection(int index, BrowseSection section) {
        }

        @Override
        public void removeSection(BrowseSection category) {
        }

        @Override
        public void removeAllSections() {
        }

        @Override
        public void selectSection(int index, boolean focusOnContent) {
        }

        @Override
        public void updateSection(VideoGroup group) {
            mUpdates.add(group);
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
            return mUpdates.isEmpty();
        }

        @Override
        public void updateBadge() {
        }

        @Override
        public void updateSectionTitle(int sectionId, String title) {
        }

        private VideoGroup lastGroupOf(int sectionId) {
            for (int i = mUpdates.size() - 1; i >= 0; i--) {
                VideoGroup group = mUpdates.get(i);
                if (group.getSection() != null && group.getSection().getId() == sectionId && !group.getVideos().isEmpty()) {
                    return group;
                }
            }

            return null;
        }
    }
}
