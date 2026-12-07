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

    /** The sidebar hides unused sections behind More (UTB-859): only the modern rail does it, the classic skin shows every section */
    default boolean hidesUnusedSections() {
        return false;
    }

    /**
     * The Results section's filter row (UTB-1083): the labels in the owner's order with the selected index, shown while the
     * Results section is open and hidden for any other section. Only the modern skin draws it (as the search screen's chips);
     * the classic skin and any view without a chip row keep the section on All.
     */
    default void showResultsFilter(List<String> labels, int selected) {
    }
}
