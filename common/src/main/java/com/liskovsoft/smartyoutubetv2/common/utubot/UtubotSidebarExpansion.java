package com.liskovsoft.smartyoutubetv2.common.utubot;

/**
 * The More item's state (UTB-859): collapsed, or expanded to show the hidden sections. Selecting the item toggles it, Back and
 * leaving the sidebar collapse it. Pure: no Android types.
 */
public final class UtubotSidebarExpansion {
    private boolean mExpanded;

    public boolean isExpanded() {
        return mExpanded;
    }

    /**
     * The More or Less item was selected
     *
     * @return true when the state changed
     */
    public boolean toggle() {
        mExpanded = !mExpanded;
        return true;
    }

    /**
     * Back, or the focus leaving the sidebar
     *
     * @return true when it was expanded and is now collapsed
     */
    public boolean collapse() {
        if (!mExpanded) {
            return false;
        }

        mExpanded = false;
        return true;
    }
}
