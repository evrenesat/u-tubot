package com.liskovsoft.smartyoutubetv2.common.app.presenters.settings;

import android.content.Context;

import com.liskovsoft.sharedutils.mylogger.Log;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

/**
 * The index of every setting: its title, the help text under it, the section path that leads to it and the rows to open
 * it. It's made at build time (a unit test walks the presenters and writes assets/settings_index.json, see
 * SettingsIndexWalker), so the app reads a file and never walks the settings itself.
 */
public final class SettingsIndex {
    private static final String TAG = SettingsIndex.class.getSimpleName();
    public static final String ASSET = "settings_index.json";
    private static final int VERSION = 1;
    private static SettingsIndex sLoaded;

    /**
     * One row to run to open a setting: its position in the list it's in (the settings list for the first row, the cards of
     * the section open for the others, both in the order of their own getItems) and the size of that list when the index was
     * made. A list of another size is another build's: the row is not run.
     */
    public static final class Step {
        public final int index;
        public final int size;

        public Step(int index, int size) {
            this.index = index;
            this.size = size;
        }
    }

    /**
     * One setting: what it is called, its help text (may be empty), the path of its sections (e.g. "System > General") and
     * how it's opened: the rows to run in turn, the last one opens the dialog that holds the setting.
     */
    public static final class Entry {
        public final String title;
        public final String help;
        public final String path;
        public final String dialogTitle;
        public final List<Step> steps;

        public Entry(String title, String help, String path, String dialogTitle, List<Step> steps) {
            this.title = title;
            this.help = help == null ? "" : help;
            this.path = path == null ? "" : path;
            this.dialogTitle = dialogTitle == null ? "" : dialogTitle;
            this.steps = Collections.unmodifiableList(new ArrayList<>(steps));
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

    /**
     * The index shipped in the app, read on the first search and kept. Null when the asset is missing or broken.
     */
    public static synchronized SettingsIndex loadFromAssets(Context context) {
        if (sLoaded == null) {
            try (InputStream in = context.getApplicationContext().getAssets().open(ASSET)) {
                sLoaded = fromJson(readAll(in));
            } catch (IOException | JSONException e) {
                Log.e(TAG, "Settings index not loaded: %s", e.getMessage());
            }
        }

        return sLoaded;
    }

    public String toJson() {
        try {
            JSONArray entries = new JSONArray();
            for (Entry entry : mEntries) {
                JSONObject object = new JSONObject();
                object.put("title", entry.title);
                object.put("help", entry.help);
                object.put("path", entry.path);
                object.put("dialog", entry.dialogTitle);
                JSONArray steps = new JSONArray();
                for (Step step : entry.steps) {
                    JSONArray pair = new JSONArray();
                    pair.put(step.index);
                    pair.put(step.size);
                    steps.put(pair);
                }
                object.put("steps", steps);
                entries.put(object);
            }

            JSONObject root = new JSONObject();
            root.put("version", VERSION);
            root.put("entries", entries);
            return root.toString(2) + "\n";
        } catch (JSONException e) {
            throw new IllegalStateException(e);
        }
    }

    public static SettingsIndex fromJson(String json) throws JSONException {
        JSONObject root = new JSONObject(json);
        if (root.getInt("version") != VERSION) {
            throw new JSONException("Unknown settings index version");
        }

        JSONArray entries = root.getJSONArray("entries");
        List<Entry> result = new ArrayList<>();
        for (int i = 0; i < entries.length(); i++) {
            JSONObject object = entries.getJSONObject(i);
            JSONArray stepArray = object.getJSONArray("steps");
            List<Step> steps = new ArrayList<>();
            for (int j = 0; j < stepArray.length(); j++) {
                JSONArray pair = stepArray.getJSONArray(j);
                steps.add(new Step(pair.getInt(0), pair.getInt(1)));
            }
            result.add(new Entry(object.getString("title"), object.getString("help"), object.getString("path"),
                    object.getString("dialog"), steps));
        }

        return new SettingsIndex(result);
    }

    private static String readAll(InputStream in) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buffer = new byte[8192];
        int read;
        while ((read = in.read(buffer)) != -1) {
            out.write(buffer, 0, read);
        }

        return new String(out.toByteArray(), StandardCharsets.UTF_8);
    }
}
