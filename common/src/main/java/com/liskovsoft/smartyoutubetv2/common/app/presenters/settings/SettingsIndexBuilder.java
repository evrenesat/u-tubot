package com.liskovsoft.smartyoutubetv2.common.app.presenters.settings;

import android.content.Context;

import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.SettingsItem;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.OptionCategory;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.OptionItem;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.AppDialogPresenter;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.SettingsCardsPresenter;
import com.liskovsoft.smartyoutubetv2.common.misc.AppDataSourceManager;

import java.util.ArrayList;
import java.util.List;

/**
 * Builds the {@link SettingsIndex} by walking the settings presenters in record mode: every dialog and card a row opens is
 * captured instead of shown, so nothing on the screen changes. Only the code that builds the dialogs runs; no row's action
 * is run. Runs on the main thread, where the presenters' singletons are used.
 */
public final class SettingsIndexBuilder {
    private final Context mContext;
    private final List<SettingsIndex.Entry> mEntries = new ArrayList<>();
    // The sections being walked, outermost first, e.g. "System", "General", and the rows that open each one
    private final List<String> mPath = new ArrayList<>();
    private final List<Runnable> mSteps = new ArrayList<>();

    private final RowObserver mObserver;

    private SettingsIndexBuilder(Context context, RowObserver observer) {
        mContext = context.getApplicationContext();
        mObserver = observer;
    }

    /**
     * Walks the settings on the calling thread, the main one
     */
    public static SettingsIndex build(Context context) {
        return new SettingsIndexBuilder(context, null).walk();
    }

    /**
     * Walks the settings and tells each row it sees, as (dialog title, row title), to the observer: the check that the index
     * has every row a presenter shows (see the test of the index)
     */
    public static SettingsIndex build(Context context, RowObserver observer) {
        return new SettingsIndexBuilder(context, observer).walk();
    }

    public interface RowObserver {
        void onRow(String dialogTitle, String rowTitle);
    }

    private SettingsIndex walk() {
        AppDialogPresenter dialogs = AppDialogPresenter.instance(mContext);
        SettingsCardsPresenter cards = SettingsCardsPresenter.instance(mContext);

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

        if (mObserver != null) {
            for (OptionCategory category : categories) {
                for (OptionItem option : category.options) {
                    if (option.getTitle() != null) {
                        mObserver.onRow(title, option.getTitle().toString());
                    }
                }
            }
        }
        // The last row walked opened this dialog: it names the dialog, so the path is the sections above it
        String path = String.join(" > ", mPath.subList(0, Math.max(0, mPath.size() - 1)));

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
