package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;
import android.content.Intent;

import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

/**
 * The Real-Debrid films developer entry: the Films feature is on for the built-in flavor (issue 373), and the film screen opens only with an
 * address and an IMDb id set.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotFilmsDeveloperPresenterTest {
    private Context mContext;
    private UtubotSettings mSettings;

    @Before
    public void setUp() {
        mContext = RuntimeEnvironment.getApplication();
        mSettings = UtubotSettings.instance(mContext);
    }

    @Test
    public void theFeatureIsOnForTheBuiltInFlavor() {
        if (!UtubotSettings.isBuiltIn()) {
            return;
        }

        assertTrue(mSettings.isFilmsDeveloperEnabled());
        assertNull(UtubotFilmsDeveloperPresenter.instance(mContext).filmsIntent());
    }

    @Test
    public void theIntentNeedsAnAddressAndAnId() {
        if (!UtubotSettings.isBuiltIn()) {
            return;
        }

        assertNull(UtubotFilmsDeveloperPresenter.instance(mContext).filmsIntent());

        mSettings.setFilmsAddonUrl("https://addon.example/realdebrid={token}");
        mSettings.setFilmsImdbId(" tt0944947 ");
        Intent intent = UtubotFilmsDeveloperPresenter.instance(mContext).filmsIntent();

        assertNotNull(intent);
        assertEquals(UtubotFilmsDeveloperPresenter.FILMS_ACTIVITY, intent.getComponent().getClassName());
        assertEquals("tt0944947", intent.getStringExtra(UtubotFilmsDeveloperPresenter.EXTRA_ID));
        assertEquals("movie", intent.getStringExtra(UtubotFilmsDeveloperPresenter.EXTRA_TYPE));
        assertFalse("the token never rides the intent", intent.getExtras().toString().contains("token"));

        mSettings.setFilmsImdbId("");
        assertNull(UtubotFilmsDeveloperPresenter.instance(mContext).filmsIntent());
    }
}
