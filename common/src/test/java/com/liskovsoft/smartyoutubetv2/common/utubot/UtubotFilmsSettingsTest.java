package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.app.Activity;

import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.OptionCategory;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.OptionItem;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.AppDialogPresenter;

import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import java.lang.reflect.Field;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;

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
    public void theSectionHasTheSevenFilmsOptionsInOrder() {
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
                mActivity.getString(R.string.utubot_films_buffer),
                mActivity.getString(R.string.utubot_films_addon),
                mActivity.getString(R.string.utubot_films_stremio_sync)), titles);

        // The two preferences that flip a state are switches; the rule, the threshold, the buffer, the addon note and the sync status are rows to open
        assertEquals(Arrays.asList(OptionCategory.TYPE_SINGLE_SWITCH, OptionCategory.TYPE_SINGLE_SWITCH, OptionCategory.TYPE_SINGLE_BUTTON,
                OptionCategory.TYPE_SINGLE_BUTTON, OptionCategory.TYPE_SINGLE_BUTTON, OptionCategory.TYPE_SINGLE_BUTTON,
                OptionCategory.TYPE_SINGLE_BUTTON), types);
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

    @Test
    public void theFilmBufferButtonShowsTheStoredChoiceAfterFewStreams() {
        UtubotSettings settings = UtubotSettings.instance(mActivity);
        OptionCategory buffer = categories().get(4);

        assertEquals(mActivity.getString(R.string.utubot_films_buffer), buffer.options.get(0).getTitle().toString());
        assertEquals(OptionCategory.TYPE_SINGLE_BUTTON, buffer.type);

        settings.setFilmBuffer("auto");
        assertEquals(mActivity.getString(R.string.utubot_films_buffer_auto), categories().get(4).options.get(0).getDescription().toString());

        settings.setFilmBuffer("high");
        assertEquals(mActivity.getString(R.string.utubot_films_buffer_high), categories().get(4).options.get(0).getDescription().toString());

        settings.setFilmBuffer("highest");
        assertEquals(mActivity.getString(R.string.utubot_films_buffer_highest), categories().get(4).options.get(0).getDescription().toString());
    }

    @Test
    public void choosingHighStoresHigh() throws Exception {
        UtubotSettings settings = UtubotSettings.instance(mActivity);
        settings.setFilmBuffer("auto");
        AppDialogPresenter previous = (AppDialogPresenter) getStatic(AppDialogPresenter.class, "sInstance");
        TestDialog dialog = new TestDialog(mActivity);
        setStatic(AppDialogPresenter.class, "sInstance", dialog);

        try {
            OptionCategory buffer = categories().get(4);
            buffer.options.get(0).onSelect(true);

            assertEquals(1, dialog.categories.size());
            OptionCategory radio = dialog.categories.get(0);
            assertEquals(mActivity.getString(R.string.utubot_films_buffer), radio.title.toString());

            for (OptionItem item : radio.options) {
                assertEquals(mActivity.getString(R.string.utubot_films_buffer_desc), item.getDescription().toString());
            }

            OptionItem high = null;
            for (OptionItem item : radio.options) {
                if (mActivity.getString(R.string.utubot_films_buffer_high).contentEquals(item.getTitle())) {
                    high = item;
                }
            }

            assertNotNull("the dialog offers High", high);
            assertFalse("High is not selected while Auto is stored", high.isSelected());
            high.onSelect(true);
            assertEquals("high", settings.getFilmBuffer());
        } finally {
            setStatic(AppDialogPresenter.class, "sInstance", previous);
        }
    }

    @Test
    public void aStoredUnknownFilmBufferReadsAsAuto() {
        UtubotSettings settings = UtubotSettings.instance(mActivity);
        StoredSettings.prefsOf(settings).edit().putString("film_buffer", "something_else").apply();

        assertEquals("auto", settings.getFilmBuffer());
        assertEquals(mActivity.getString(R.string.utubot_films_buffer_auto),
                categories().get(4).options.get(0).getDescription().toString());
    }

    private List<OptionCategory> categories() {
        return UtubotFilmsSettingsPresenter.instance(mActivity).buildCategories();
    }

    private static Object getStatic(Class<?> type, String name) throws Exception {
        Field field = type.getDeclaredField(name);
        field.setAccessible(true);

        return field.get(null);
    }

    private static void setStatic(Class<?> type, String name, Object value) throws Exception {
        Field field = type.getDeclaredField(name);
        field.setAccessible(true);
        field.set(null, value);
    }

    private static final class TestDialog extends AppDialogPresenter {
        final List<OptionCategory> categories = new ArrayList<>();

        TestDialog(Activity activity) {
            super(activity);
        }

        @Override
        public void appendRadioCategory(CharSequence categoryTitle, List<OptionItem> items) {
            categories.add(OptionCategory.radioList(categoryTitle, items));
        }

        @Override
        public void showDialog(CharSequence dialogTitle, Runnable onFinish) {
        }
    }
}
