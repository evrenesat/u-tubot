package com.liskovsoft.smartyoutubetv2.common.misc;

import android.content.Context;

import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.SettingsItem;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import java.util.ArrayList;
import java.util.List;

import static org.junit.Assert.assertEquals;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class AppDataSourceManagerSettingsTest {
    /**
     * The main settings list: "Search settings" first, then the sections as before
     */
    @Test
    public void searchSettingsIsTheFirstRow() {
        Context context = RuntimeEnvironment.getApplication();
        List<SettingsItem> items = AppDataSourceManager.instance().getSettingItems(context);

        assertEquals(context.getString(R.string.utubot_settings_search), items.get(0).title);
    }

    /**
     * The sections after the search row are the ones they were before it was added
     */
    @Test
    public void sectionsAfterTheSearchAreUnchanged() {
        Context context = RuntimeEnvironment.getApplication();
        List<String> titles = new ArrayList<>();
        for (SettingsItem item : AppDataSourceManager.instance().getSettingItems(context)) {
            titles.add(item.title);
        }

        assertEquals(context.getString(R.string.settings_accounts), titles.get(1));
        assertEquals(context.getString(R.string.settings_system), titles.get(2));
        assertEquals(context.getString(R.string.settings_main_ui), titles.get(3));
        assertEquals(context.getString(R.string.settings_content_filtering), titles.get(4));
        assertEquals(context.getString(R.string.settings_player), titles.get(5));
        assertEquals(context.getString(R.string.settings_search), titles.get(6));
    }
}
