package com.liskovsoft.smartyoutubetv2.common.app.presenters.settings;

import android.content.Context;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.SettingsItem;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.OptionCategory;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.OptionItem;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.AppDialogPresenter;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.SettingsCardsPresenter;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.service.SidebarService;
import com.liskovsoft.smartyoutubetv2.common.misc.AppDataSourceManager;
import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.misc.AiSListManager;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotManager;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotSettings;

import android.content.SharedPreferences;
import android.content.pm.PackageInfo;

import org.robolectric.Shadows;
import org.robolectric.util.ReflectionHelpers;

import java.io.File;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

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
     * Empties the app's preferences and sets the package version, so the index doesn't take in what another test stored (a
     * server address, a sync status) or a null version. The snapshot taken first is what restore() puts back, so the other
     * tests keep the state they set.
     */
    static Snapshot resetState(Context context) {
        Context app = context.getApplicationContext();
        Snapshot snapshot = new Snapshot(app);
        ReflectionHelpers.setStaticField(UtubotSettings.class, "sInstance", null);
        ReflectionHelpers.setStaticField(UtubotManager.class, "sInstance", null);
        ReflectionHelpers.setStaticField(AiSListManager.class, "sInstance", null);

        for (String name : snapshot.prefs.keySet()) {
            app.getSharedPreferences(name, Context.MODE_PRIVATE).edit().clear().commit();
        }

        PackageInfo info = new PackageInfo();
        info.packageName = app.getPackageName();
        info.versionName = VERSION_NAME;
        Shadows.shadowOf(app.getPackageManager()).installPackage(info);
        return snapshot;
    }

    static final class Snapshot {
        private final Context mApp;
        private final UtubotSettings mSettings;
        private final UtubotManager mManager;
        private final AiSListManager mAiSList;
        private final Map<String, Map<String, ?>> prefs = new HashMap<>();

        private Snapshot(Context app) {
            mApp = app;
            mSettings = ReflectionHelpers.getStaticField(UtubotSettings.class, "sInstance");
            mManager = ReflectionHelpers.getStaticField(UtubotManager.class, "sInstance");
            mAiSList = ReflectionHelpers.getStaticField(AiSListManager.class, "sInstance");
            File[] files = new File(app.getApplicationInfo().dataDir, "shared_prefs").listFiles();
            if (files != null) {
                for (File file : files) {
                    String name = file.getName();
                    if (name.endsWith(".xml")) {
                        String prefsName = name.substring(0, name.length() - ".xml".length());
                        prefs.put(prefsName, new HashMap<>(app.getSharedPreferences(prefsName, Context.MODE_PRIVATE).getAll()));
                    }
                }
            }
        }

        void restore() {
            ReflectionHelpers.setStaticField(UtubotSettings.class, "sInstance", mSettings);
            ReflectionHelpers.setStaticField(UtubotManager.class, "sInstance", mManager);
            ReflectionHelpers.setStaticField(AiSListManager.class, "sInstance", mAiSList);
            for (Map.Entry<String, Map<String, ?>> file : prefs.entrySet()) {
                SharedPreferences.Editor editor = mApp.getSharedPreferences(file.getKey(), Context.MODE_PRIVATE).edit().clear();
                for (Map.Entry<String, ?> entry : file.getValue().entrySet()) {
                    putRaw(editor, entry.getKey(), entry.getValue());
                }
                editor.commit();
            }
        }

        private static void putRaw(SharedPreferences.Editor editor, String key, Object value) {
            if (value instanceof String) {
                editor.putString(key, (String) value);
            } else if (value instanceof Boolean) {
                editor.putBoolean(key, (Boolean) value);
            } else if (value instanceof Integer) {
                editor.putInt(key, (Integer) value);
            } else if (value instanceof Long) {
                editor.putLong(key, (Long) value);
            } else if (value instanceof Float) {
                editor.putFloat(key, (Float) value);
            } else if (value instanceof Set) {
                @SuppressWarnings("unchecked")
                Set<String> set = (Set<String>) value;
                editor.putStringSet(key, set);
            }
        }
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
                if (rowTitle.startsWith(mContext.getString(R.string.aislist_status).split(":")[0] + ":")) {
                    rowTitle = mContext.getString(R.string.aislist_status_not_loaded);
                }
                if (rowTitle.equals(mContext.getString(R.string.utubot_film_cache)) && !help.isEmpty()) {
                    help = mContext.getString(R.string.utubot_film_cache_desc);
                }
                if (rowTitle.equals(mContext.getString(R.string.utubot_films_buffer)) && !help.isEmpty()) {
                    help = mContext.getString(R.string.utubot_films_buffer_desc);
                }
                mEntries.add(new SettingsIndex.Entry(rowTitle, help, path, title, new ArrayList<>(mSteps)));
            }
        }
    }
}
