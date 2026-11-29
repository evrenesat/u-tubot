package com.liskovsoft.smartyoutubetv2.common.app.presenters;

import android.content.Intent;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.SettingsItem;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.BrowsePresenterProcessedTest.FakeBrowseView;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsDeveloperPresenter;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsSection;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotSettings;

import org.junit.After;
import org.junit.Assume;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.Shadows;
import org.robolectric.annotation.Config;

import java.lang.reflect.Field;
import java.util.List;
import java.util.Map;
import java.util.concurrent.Callable;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

/**
 * Films on the main sidebar opens with one press of OK: both sidebars ask {@code openSectionApp} first, it starts the films home
 * at once, and the Films page behind the rail item holds no "Open Films" tile to press a second time.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class BrowsePresenterFilmsEntryTest {
    private FakeBrowseView mView;
    private BrowsePresenter mPresenter;

    @Before
    public void setUp() {
        Assume.assumeTrue(UtubotSettings.isBuiltIn());
        BrowsePresenter.unhold();
        mView = Robolectric.buildActivity(FakeBrowseView.class).setup().get();
        UtubotSettings.instance(mView).setFilmsDeveloperEnabled(true);
        mPresenter = BrowsePresenter.instance(mView);
        mPresenter.setView(mView);
    }

    @After
    public void tearDown() {
        UtubotSettings.instance(mView).setFilmsDeveloperEnabled(false);
        BrowsePresenter.unhold();
    }

    @Test
    public void oneClickOnTheFilmsRailItemStartsTheFilmsHome() {
        assertTrue(mPresenter.openSectionApp(UtubotFilmsSection.ID));

        Intent started = Shadows.shadowOf(mView).getNextStartedActivity();

        assertNotNull("the films home was not started", started);
        assertEquals(UtubotFilmsDeveloperPresenter.HOME_ACTIVITY, started.getComponent().getClassName());
        assertNull("only one screen is started", Shadows.shadowOf(mView).getNextStartedActivity());
    }

    @Test
    public void otherSectionsAreNotApps() {
        assertFalse(mPresenter.openSectionApp(0));
        assertNull(Shadows.shadowOf(mView).getNextStartedActivity());
    }

    @Test
    public void theFilmsPageHasNoTileToPressASecondTime() throws Exception {
        Field field = BrowsePresenter.class.getDeclaredField("mSettingsGridMapping");
        field.setAccessible(true);
        Map<Integer, Callable<List<SettingsItem>>> mapping = (Map<Integer, Callable<List<SettingsItem>>>) field.get(mPresenter);

        assertTrue(mapping.containsKey(UtubotFilmsSection.ID));
        assertTrue(mapping.get(UtubotFilmsSection.ID).call().isEmpty());
    }
}
