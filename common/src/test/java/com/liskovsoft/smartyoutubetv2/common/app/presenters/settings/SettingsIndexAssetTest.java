package com.liskovsoft.smartyoutubetv2.common.app.presenters.settings;

import android.content.Context;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import java.io.File;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class SettingsIndexAssetTest {
    private static final String ASSET_PATH = "src/main/assets/" + SettingsIndex.ASSET;

    /**
     * The index shipped in the app is the walk of the settings as they are. Run with UTUBOT_WRITE_SETTINGS_INDEX=1 to write it
     * after a change to the settings; without it the test fails when the committed asset is out of date.
     */
    @Test
    public void committedIndexMatchesTheSettings() throws Exception {
        Context context = RuntimeEnvironment.getApplication();
        String built = SettingsIndexWalker.walk(context).toJson();
        File asset = new File(ASSET_PATH);

        if ("1".equals(System.getenv("UTUBOT_WRITE_SETTINGS_INDEX"))) {
            Files.write(asset.toPath(), built.getBytes(StandardCharsets.UTF_8));
        }

        String committed = new String(Files.readAllBytes(asset.toPath()), StandardCharsets.UTF_8);
        assertEquals("settings_index.json is out of date: run the test with UTUBOT_WRITE_SETTINGS_INDEX=1", committed, built);
    }

    @Test
    public void indexHasEveryTopLevelRowAndItsEntries() throws Exception {
        Context context = RuntimeEnvironment.getApplication();
        SettingsIndex index = SettingsIndex.fromJson(new String(Files.readAllBytes(new File(ASSET_PATH).toPath()), StandardCharsets.UTF_8));

        assertFalse(index.isEmpty());
        for (SettingsIndex.Entry entry : index.getEntries()) {
            assertFalse(entry.steps.isEmpty());
            assertTrue(entry.steps.get(0).size > 0);
        }
    }
}
