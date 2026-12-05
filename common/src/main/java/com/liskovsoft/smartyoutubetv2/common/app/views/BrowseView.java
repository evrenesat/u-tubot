package com.liskovsoft.smartyoutubetv2.common.app.views;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.SettingsGroup;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.models.errors.ErrorFragmentData;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.BrowseSection;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.VideoGroup;

import java.util.List;

public interface BrowseView {
    void addSection(int index, BrowseSection section);
    void removeSection(BrowseSection category);
    void removeAllSections();
    void selectSection(int index, boolean focusOnContent);
    void updateSection(VideoGroup group);
    void updateSection(SettingsGroup group);
    void clearSection(BrowseSection section);
    void selectSectionItem(int index);
    void selectSectionItem(Video item);
    void showError(ErrorFragmentData data);
    void showProgressBar(boolean show);
    boolean isProgressBarShowing();
    void showRefreshing(boolean show);
    void focusOnContent();
    boolean isEmpty();
    void updateBadge();
    void updateSectionTitle(int sectionId, String title);

    /**
     * The view shows a More item for the sections hidden by use (UTB-859). The classic browse screen doesn't: nothing is hidden there
     */
    default boolean canHideSections() {
        return false;
    }

    /**
     * The sidebar's entries in one step (UTB-859): the focus stays on the item focused and the open section isn't reloaded
     */
    default void updateSidebarSections(List<BrowseSection> sections) {
        removeAllSections();
        for (int i = 0; i < sections.size(); i++) {
            addSection(i, sections.get(i));
        }
    }
}
