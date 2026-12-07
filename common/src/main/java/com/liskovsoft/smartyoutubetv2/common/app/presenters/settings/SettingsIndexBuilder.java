package com.liskovsoft.smartyoutubetv2.common.app.presenters.settings;

import android.content.Context;

import com.liskovsoft.sharedutils.mylogger.Log;
import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.SettingsItem;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.OptionCategory;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.OptionItem;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.AppDialogPresenter;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.SettingsCardsPresenter;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.service.SidebarService;
import com.liskovsoft.smartyoutubetv2.common.misc.AppDataSourceManager;

import java.util.ArrayList;
import java.util.List;

/**
 * Builds the {@link SettingsIndex} by walking the settings presenters in record mode: every dialog and card a row opens is
 * captured instead of shown, so nothing on the screen changes. Only the code that builds the dialogs runs; no row's action
 * is run. Runs on a background thread (see AppDataSourceManager.startSettingsIndex).
 */
public final class SettingsIndexBuilder {
    private static final String TAG = SettingsIndexBuilder.class.getSimpleName();
    private final Context mContext;
    private final List<SettingsIndex.Entry> mEntries = new ArrayList<>();
    // The sections being walked, outermost first, e.g. "System", "General", and the rows that open each one
    private final List<String> mPath = new ArrayList<>();
    private final List<Runnable> mSteps = new ArrayList<>();

    private final Listener mListener;

    private SettingsIndexBuilder(Context context, Listener listener) {
        mContext = context.getApplicationContext();
        mListener = listener;
    }

    /**
     * Walks the settings on the calling thread
     */
    public static SettingsIndex build(Context context) {
        return new SettingsIndexBuilder(context, null).walk();
    }

    /**
     * Walks the settings and reports to the listener what the presenters show, before the index filters it (see the test of
     * the index)
     */
    public static SettingsIndex build(Context context, Listener listener) {
        return new SettingsIndexBuilder(context, listener).walk();
    }

    public interface Listener {
        /**
         * Every option a dialog shows, with a null title too
         */
        void onOption(String dialogTitle, String rowTitle);

        /**
         * A presenter that couldn't be walked: the rest of the walk goes on
         */
        void onFailure(String rowTitle, RuntimeException error);
    }

    private SettingsIndex walk() {
        AppDialogPresenter dialogs = AppDialogPresenter.instance(mContext);
        SettingsCardsPresenter cards = SettingsCardsPresenter.instance(mContext);
        // The sidebar is made by the main settings list; a walk that makes it must not leave it listening to the profiles
        boolean hadSidebar = SidebarService.peekInstance() != null;

        dialogs.setRecorder(this::recordDialog);
        cards.setRecorder(this::recordCards);

        try {
            for (SettingsItem item : AppDataSourceManager.instance().getSettingItems(mContext)) {
                // The search opens the index itself, it has no settings to walk
                if (!item.title.equals(mContext.getString(R.string.utubot_settings_search))) {
                    walkItem(item);
                }
            }
        } finally {
            dialogs.setRecorder(null);
            cards.setRecorder(null);

            if (!hadSidebar) {
                SidebarService.discardInstance();
            }
        }

        return new SettingsIndex(mEntries);
    }

    /**
     * A top-level row opens a card section or a dialog; the path is the row's title
     */
    private void walkItem(SettingsItem item) {
        mPath.add(item.title);
        mSteps.add(item.onClick);
        try {
            item.onClick.run();
        } catch (RuntimeException e) {
            // One presenter that can't be walked must not hide the others from the search
            Log.e(TAG, "Settings walk failed at %s: %s", item.title, e.getMessage());
            if (mListener != null) {
                mListener.onFailure(item.title, e);
            }
        } finally {
            mPath.remove(mPath.size() - 1);
            mSteps.remove(mSteps.size() - 1);
        }
    }

    /**
     * A card section: each card opens a dialog or a deeper section. The row that opened the section already names it in the
     * path, so its title is not added again.
     */
    private void recordCards(SettingsCardsPresenter.Cards cards) {
        for (SettingsItem card : cards.getItems(mContext)) {
            walkItem(card);
        }
    }

    /**
     * Each row of the dialog is an entry. Its path is the sections walked to reach the dialog; its dialog title is what opens it.
     */
    private void recordDialog(CharSequence dialogTitle, List<OptionCategory> categories, boolean isNestedTitlesEnabled,
                              CharSequence titlePrefix) {
        String title = dialogTitle != null ? dialogTitle.toString() : "";

        if (mListener != null) {
            for (OptionCategory category : categories) {
                for (OptionItem option : category.options) {
                    mListener.onOption(title, option.getTitle() != null ? option.getTitle().toString() : null);
                }
            }
        }
        // The last row walked opened this dialog: it names the dialog, so the path is the sections above it. A top-level row
        // that opens the dialog directly is the only section above it: its own title.
        String path = String.join(" > ", mPath.subList(0, Math.max(0, mPath.size() - 1)));
        if (path.isEmpty() && !mPath.isEmpty()) {
            path = mPath.get(0);
        }

        for (OptionCategory category : categories) {
            for (OptionItem option : category.options) {
                if (option.getTitle() == null) {
                    continue;
                }

                String rowTitle = option.getTitle().toString();
                String help = option.getDescription() != null ? option.getDescription().toString() : "";
                mEntries.add(new SettingsIndex.Entry(rowTitle, help, path, title, rowTitle, mSteps));

            }
        }
    }
}
