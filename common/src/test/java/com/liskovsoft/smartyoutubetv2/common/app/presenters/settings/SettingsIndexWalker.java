package com.liskovsoft.smartyoutubetv2.common.app.presenters.settings;

import android.content.Context;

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
 * captured instead of shown, so nothing on the screen changes. Test-only: it runs in a unit test that writes the index asset
 * at build time, never in the app.
 */
final class SettingsIndexWalker {
    private final Context mContext;
    private final List<SettingsIndex.Entry> mEntries = new ArrayList<>();
    private final List<String> mTitles = new ArrayList<>();
    private final List<SettingsIndex.Step> mSteps = new ArrayList<>();

    private SettingsIndexWalker(Context context) {
        mContext = context.getApplicationContext();
    }

    static SettingsIndex walk(Context context) {
        return new SettingsIndexWalker(context).run();
    }

    private SettingsIndex run() {
        AppDialogPresenter dialogs = AppDialogPresenter.instance(mContext);
        SettingsCardsPresenter cards = SettingsCardsPresenter.instance(mContext);
        boolean hadSidebar = SidebarService.peekInstance() != null;

        dialogs.setRecorder(this::recordDialog);
        cards.setRecorder(this::recordCards);

        try {
            List<SettingsItem> items = AppDataSourceManager.instance().getSettingItems(mContext);
            for (int i = 0; i < items.size(); i++) {
                walkRow(items, i);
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

    private void walkRow(List<SettingsItem> rows, int index) {
        SettingsItem item = rows.get(index);
        mTitles.add(nameOf(item.title));
        mSteps.add(new SettingsIndex.Step(index, rows.size()));
        try {
            item.onClick.run();
        } catch (RuntimeException e) {
            throw new IllegalStateException("Settings walk failed at " + item.title, e);
        } finally {
            mTitles.remove(mTitles.size() - 1);
            mSteps.remove(mSteps.size() - 1);
        }
    }

    private void recordCards(SettingsCardsPresenter.Cards section) {
        List<SettingsItem> items = section.getItems(mContext);
        for (int i = 0; i < items.size(); i++) {
            walkRow(items, i);
        }
    }

    /**
     * A row can show a value after its name, e.g. "Restore app data:\n<the folder of this device>". The name is what the index
     * keys on: the value is machine-specific and is not part of it.
     */
    static String nameOf(String title) {
        int cut = title.indexOf(":\n");
        return cut >= 0 ? title.substring(0, cut) : title;
    }

    private void recordDialog(CharSequence dialogTitle, List<OptionCategory> categories, boolean isNestedTitlesEnabled,
                              CharSequence titlePrefix) {
        String title = dialogTitle != null ? nameOf(dialogTitle.toString()) : "";
        String path = String.join(" > ", mTitles.subList(0, Math.max(0, mTitles.size() - 1)));
        if (path.isEmpty() && !mTitles.isEmpty()) {
            path = mTitles.get(0);
        }

        for (OptionCategory category : categories) {
            for (OptionItem option : category.options) {
                if (option.getTitle() == null) {
                    continue;
                }

                String rowTitle = nameOf(option.getTitle().toString());
                String help = option.getDescription() != null ? option.getDescription().toString() : "";
                mEntries.add(new SettingsIndex.Entry(rowTitle, help, path, title, new ArrayList<>(mSteps)));
            }
        }
    }
}
