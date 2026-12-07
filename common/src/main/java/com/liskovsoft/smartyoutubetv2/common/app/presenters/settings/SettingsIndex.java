package com.liskovsoft.smartyoutubetv2.common.app.presenters.settings;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

/**
 * The index of every setting: its title, the help text under it and the section path that leads to it. It's made from
 * the presenters themselves (see {@link SettingsIndexBuilder}), never by hand, so a new setting is found without an entry here.
 */
public final class SettingsIndex {
    /**
     * One setting: what it is called, its help text (may be empty), the path of its sections (e.g. "System > General") and
     * how it's opened: the rows to run in turn (see openSteps), the dialog's title and the row's title in it.
     */
    public static final class Entry {
        public final String title;
        public final String help;
        public final String path;
        public final String dialogTitle;
        public final String rowTitle;
        // The rows that lead to the dialog, outermost first: the top-level row, then each card. The last one opens the dialog.
        public final List<Runnable> openSteps;

        public Entry(String title, String help, String path, String dialogTitle, String rowTitle, List<Runnable> openSteps) {
            this.title = title;
            this.help = help == null ? "" : help;
            this.path = path == null ? "" : path;
            this.dialogTitle = dialogTitle;
            this.rowTitle = rowTitle;
            this.openSteps = Collections.unmodifiableList(new ArrayList<>(openSteps));
        }

        /**
         * @return the section path and the title, e.g. "System > General > Browse refresh"
         */
        public String fullPath() {
            return path.isEmpty() ? title : path + " > " + title;
        }
    }

    private final List<Entry> mEntries;

    public SettingsIndex(List<Entry> entries) {
        mEntries = Collections.unmodifiableList(new ArrayList<>(entries));
    }

    public List<Entry> getEntries() {
        return mEntries;
    }

    public boolean isEmpty() {
        return mEntries.isEmpty();
    }
}
