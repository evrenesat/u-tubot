package com.liskovsoft.smartyoutubetv2.tv.ui.search;

import android.view.View;
import android.view.ViewTreeObserver;

import com.liskovsoft.smartyoutubetv2.common.app.presenters.SearchPresenter;

/**
 * Tells the search presenter that its screen is resumed and has the window focus: the point where a pending mic press may record.
 */
public final class SearchShown {
    private SearchShown() {
    }

    /** Call from onResume; the presenter hears of it at once when the window has the focus, else when it gets it */
    public static void onResume(View anchor, SearchPresenter presenter) {
        if (anchor == null) {
            presenter.onViewShown();
            return;
        }

        if (anchor.hasWindowFocus()) {
            anchor.post(presenter::onViewShown);
            return;
        }

        ViewTreeObserver.OnWindowFocusChangeListener[] holder = new ViewTreeObserver.OnWindowFocusChangeListener[1];
        holder[0] = hasFocus -> {
            if (hasFocus) {
                anchor.getViewTreeObserver().removeOnWindowFocusChangeListener(holder[0]);
                anchor.post(presenter::onViewShown);
            }
        };
        anchor.getViewTreeObserver().addOnWindowFocusChangeListener(holder[0]);
    }

    public static void onPause(SearchPresenter presenter) {
        presenter.onViewHidden();
    }
}
