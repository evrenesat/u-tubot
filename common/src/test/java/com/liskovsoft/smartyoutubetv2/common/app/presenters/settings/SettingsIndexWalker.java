package com.liskovsoft.smartyoutubetv2.common.app.presenters.settings;

import android.content.Context;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.SettingsItem;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.OptionCategory;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.OptionItem;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.AppDialogPresenter;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.SettingsCardsPresenter;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.service.SidebarService;
import com.liskovsoft.smartyoutubetv2.common.misc.AppDataSourceManager;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotSettings;

import android.content.pm.PackageInfo;

import org.robolectric.Shadows;
import org.robolectric.util.ReflectionHelpers;

import java.io.File;
import java.util.ArrayList;
import java.util.List;

/**
 * Builds the {@link SettingsIndex} by walking the settings presenters in record mode: every dialog and card a row opens is
 * captured instead of shown, so nothing on the screen changes. Test-only: it runs in a unit test that writes the index asset
 * at build time, never in the app.
 */
final class SettingsIndexWalker {
    static final String VERSION_NAME = "0.0.0";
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

    /**
     * Puts the app back to a clean install before a walk: every preference file is emptied and the package has a version name,
     * so the index doesn't take in what another test stored (a server address, a sync status) or a null version
     */
    static void resetState(Context context) {
        Context app = context.getApplicationContext();
        ReflectionHelpers.setStaticField(UtubotSettings.class, "sInstance", null);
        File[] files = new File(app.getApplicationInfo().dataDir, "shared_prefs").listFiles();
        if (files != null) {
            for (File file : files) {
                String name = file.getName();
                if (name.endsWith(".xml")) {
                    app.getSharedPreferences(name.substring(0, name.length() - ".xml".length()), Context.MODE_PRIVATE)
                            .edit().clear().commit();
                }
            }
        }

        PackageInfo info = new PackageInfo();
        info.packageName = app.getPackageName();
        info.versionName = VERSION_NAME;
        Shadows.shadowOf(app.getPackageManager()).installPackage(info);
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
     * A row can show a value after its name, e.g. "Restore app data:\n<the folder of this device>", and a title can carry the
     * app version (the walk's test version, "Up to date (0.0.0)" or "u·tubot 0.0.0"). The name is what the index keys on: the
     * values are machine-specific and are not part of it.
     */
    static String nameOf(String title) {
        int cut = title.indexOf(":\n");
        String name = cut >= 0 ? title.substring(0, cut) : title;
        name = name.replace(" (" + VERSION_NAME + ")", "");
        return name.endsWith(" " + VERSION_NAME) ? name.substring(0, name.length() - VERSION_NAME.length() - 1) : name;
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
