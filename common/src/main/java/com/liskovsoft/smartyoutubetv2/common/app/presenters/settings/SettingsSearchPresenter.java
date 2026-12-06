package com.liskovsoft.smartyoutubetv2.common.app.presenters.settings;

import android.content.Context;

import com.liskovsoft.sharedutils.helpers.MessageHelpers;
import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.OptionItem;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.UiOptionItem;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.AppDialogPresenter;
import com.liskovsoft.smartyoutubetv2.common.utils.SimpleEditDialog;

import java.util.List;

/**
 * "Search settings": the query is typed (Leanback keyboard or voice) and the results are the settings that match it, with
 * their section path and help text. OK on a result opens that setting's dialog.
 */
public class SettingsSearchPresenter {
    private final Context mContext;
    private final SettingsIndex mIndex;

    private SettingsSearchPresenter(Context context, SettingsIndex index) {
        mContext = context;
        mIndex = index;
    }

    /**
     * @param index the index built by {@link SettingsIndexBuilder}
     */
    public static void show(Context context, SettingsIndex index) {
        if (index == null) {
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
        return entry.help.isEmpty() ? entry.path : entry.path + "\n" + entry.help;
    }

    /**
     * Opens the setting the way its row does: the same walk of the sections, then its dialog
     */
    private void open(SettingsIndex.Entry entry) {
        AppDialogPresenter.instance(mContext).closeDialog();

        for (Runnable step : entry.openSteps) {
            step.run();
        }
    }
}
