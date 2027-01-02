package com.liskovsoft.smartyoutubetv2.common.app.presenters.settings;

import android.content.Context;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.SettingsItem;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.SettingsCardsPresenter;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.service.SidebarService;
import com.liskovsoft.smartyoutubetv2.common.misc.AppDataSourceManager;

import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertTrue;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class SettingsIndexReplayTest {
    private SettingsIndexWalker.Snapshot mState;

    @Before
    public void setUp() {
        mState = SettingsIndexWalker.resetState(RuntimeEnvironment.getApplication());
    }

    @After
    public void tearDown() {
        SidebarService.discardInstance();
        mState.restore();
    }

    /**
     * Every stored chain resolves to a list of the size it was made with, at each level: the rule the search applies before
     * it runs a row. A chain that doesn't resolve means the index and the settings have drifted apart.
     */
    @Test
    public void everyStoredChainResolvesToItsSizes() {
        Context context = RuntimeEnvironment.getApplication();
        SettingsIndex index = SettingsIndexWalker.walk(context);
        SettingsCardsPresenter cards = SettingsCardsPresenter.instance(context);

        for (SettingsIndex.Entry entry : index.getEntries()) {
            List<SettingsItem> rows = AppDataSourceManager.instance().getSettingItems(context);
            for (SettingsIndex.Step step : entry.steps) {
                assertNotNull(entry.title, rows);
                assertEquals(entry.title + " at " + step.index, step.size, rows.size());
                assertTrue(entry.title, step.index < rows.size());
                rows.get(step.index).onClick.run();
                rows = cards.getTopItems(context);
            }
        }
    }
}
