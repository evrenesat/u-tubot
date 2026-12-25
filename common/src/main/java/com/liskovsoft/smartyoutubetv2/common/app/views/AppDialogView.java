package com.liskovsoft.smartyoutubetv2.common.app.views;

import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.OptionCategory;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.OptionItem;

import java.util.List;

public interface AppDialogView {
    void show(List<OptionCategory> categories, CharSequence title, boolean isExpandable, boolean isTransparent, boolean isOverlay, int id);

    /**
     * The text of a long text row of the list shown, set in place: the list is not rebuilt, so its focus stays
     * (Settings → u·tubot → Remote → Test remote keys shows the keys as they come)
     */
    void updateLongText(OptionItem item, CharSequence text);

    void finish();
    void goBack();
    void clearBackstack();
    boolean canGoBack();
    boolean isShown();
    boolean isTransparent();
    boolean isOverlay();
    boolean isPaused();
    int getViewId();
}
