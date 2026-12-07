package com.liskovsoft.smartyoutubetv2.common.app.presenters.settings;

import android.content.Context;

import com.liskovsoft.sharedutils.helpers.MessageHelpers;
import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.SettingsItem;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.OptionItem;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.UiOptionItem;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.AppDialogPresenter;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.SettingsCardsPresenter;
import com.liskovsoft.smartyoutubetv2.common.misc.AppDataSourceManager;
import com.liskovsoft.smartyoutubetv2.common.utils.SimpleEditDialog;

import java.util.ArrayList;
import java.util.List;

/**
 * "Search settings": the query is typed (Leanback keyboard or voice) and the results are the settings that match it, with
 * the dialog they open in, their section path and help text. OK on a result opens that setting's dialog.
 */
public class SettingsSearchPresenter {
    private final Context mContext;
    private final SettingsIndex mIndex;

    private SettingsSearchPresenter(Context context, SettingsIndex index) {
        mContext = context;
        mIndex = index;
    }

    /**
     * @param index the index shipped in the app (see SettingsIndex), null when it can't be read
     */
    public static void show(Context context, SettingsIndex index) {
        if (index == null || index.isEmpty()) {
            MessageHelpers.showMessage(context, R.string.utubot_settings_search_not_ready);
            return;
        }

        SimpleEditDialog.showName(context, context.getString(R.string.utubot_settings_search_title), "",
                query -> new SettingsSearchPresenter(context, index).onQuery(query));
    }

    private boolean onQuery(String query) {
        if (query == null || query.trim().isEmpty()) {
            return false;
        }

        showResults(query.trim());
        return true;
    }

    private void showResults(String query) {
        List<SettingsIndex.Entry> matches = SettingsSearch.rank(query, mIndex.getEntries());
        AppDialogPresenter dialog = AppDialogPresenter.instance(mContext);

        if (matches.isEmpty()) {
            dialog.appendSingleButton(UiOptionItem.from(mContext.getString(R.string.utubot_settings_search_no_results)));
        } else {
            for (SettingsIndex.Entry entry : matches) {
                OptionItem option = UiOptionItem.from(entry.title, resultDescription(entry), item -> open(entry));
                dialog.appendSingleButton(option);
            }
        }

        dialog.showDialog(mContext.getString(R.string.utubot_settings_search_results));
    }

    private static String resultDescription(SettingsIndex.Entry entry) {
        String line = joinNonEmpty(" \u00b7 ", entry.dialogTitle, entry.path);
        return entry.help.isEmpty() ? line : line + "\n" + entry.help;
    }

    private static String joinNonEmpty(String separator, String... parts) {
        List<String> kept = new ArrayList<>();
        for (String part : parts) {
            if (!part.isEmpty()) {
                kept.add(part);
            }
        }

        return String.join(separator, kept);
    }

    /**
     * Opens the setting the way its row does: the rows the index lists, run in turn. The first is in the settings list, each
     * next one in the section the row before opened. A row is run only when its list has the size the index was made with;
     * another size means another build, and nothing is run.
     */
    private void open(SettingsIndex.Entry entry) {
        AppDialogPresenter.instance(mContext).closeDialog();

        List<SettingsItem> rows = AppDataSourceManager.instance().getSettingItems(mContext);
        for (SettingsIndex.Step step : entry.steps) {
            if (rows == null || rows.size() != step.size || step.index < 0 || step.index >= rows.size()) {
                MessageHelpers.showMessage(mContext, R.string.utubot_settings_search_not_ready);
                return;
            }

            rows.get(step.index).onClick.run();
            rows = SettingsCardsPresenter.instance(mContext).getTopItems(mContext);
        }
    }
}
