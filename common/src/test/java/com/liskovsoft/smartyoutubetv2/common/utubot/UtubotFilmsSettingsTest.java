package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.app.Activity;

import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.OptionCategory;

import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

import static org.junit.Assert.assertEquals;

/**
 * Settings -> Films (issue 373): the films options, no longer behind the "Films developer entry" switch that used to gate them in Updates.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotFilmsSettingsTest {
    private Activity mActivity;

    @Before
    public void setUp() {
        mActivity = Robolectric.buildActivity(Activity.class).setup().get();
    }

    @Test
    public void theSectionHasTheEightFilmsOptionsInOrder() {
        List<OptionCategory> categories = UtubotFilmsSettingsPresenter.instance(mActivity).buildCategories();
        List<String> titles = new ArrayList<>();
        List<Integer> types = new ArrayList<>();

        for (OptionCategory category : categories) {
            titles.add(category.options.get(0).getTitle().toString());
            types.add(category.type);
        }

        assertEquals(Arrays.asList(
                mActivity.getString(R.string.utubot_films_show_disliked),
                mActivity.getString(R.string.utubot_films_clock),
                mActivity.getString(R.string.utubot_films_progress_conflict),
                mActivity.getString(R.string.utubot_films_few_streams),
                mActivity.getString(R.string.utubot_films_addon),
                mActivity.getString(R.string.utubot_films_rd_proxy),
                mActivity.getString(R.string.utubot_films_rd_proxy_url),
                mActivity.getString(R.string.utubot_films_stremio_sync)), titles);

        // The preferences that flip a state are switches; the rule, the threshold, the addon note, the proxy address and the sync status are rows to open
        assertEquals(Arrays.asList(OptionCategory.TYPE_SINGLE_SWITCH, OptionCategory.TYPE_SINGLE_SWITCH, OptionCategory.TYPE_SINGLE_BUTTON,
                OptionCategory.TYPE_SINGLE_BUTTON, OptionCategory.TYPE_SINGLE_BUTTON, OptionCategory.TYPE_SINGLE_SWITCH,
                OptionCategory.TYPE_SINGLE_BUTTON, OptionCategory.TYPE_SINGLE_BUTTON), types);
    }

    @Test
    public void theFewStreamsThresholdFollowsTheStoredValue() {
        UtubotSettings settings = UtubotSettings.instance(mActivity);

        settings.setFilmsFewStreams(10);
        assertEquals(mActivity.getString(R.string.utubot_films_few_streams_value, 10),
                categories().get(3).options.get(0).getDescription().toString());

        settings.setFilmsFewStreams(1);
        assertEquals(mActivity.getString(R.string.utubot_films_few_streams_value, 1),
                categories().get(3).options.get(0).getDescription().toString());
    }

    private List<OptionCategory> categories() {
        return UtubotFilmsSettingsPresenter.instance(mActivity).buildCategories();
    }
}
