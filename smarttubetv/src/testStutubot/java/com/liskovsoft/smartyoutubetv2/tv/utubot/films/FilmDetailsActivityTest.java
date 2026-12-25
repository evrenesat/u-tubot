package com.liskovsoft.smartyoutubetv2.tv.utubot.films;

import android.app.Application;
import android.content.Intent;
import android.view.View;
import android.view.ViewGroup;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsBrowse;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsCatalog;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsProgress;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotScreenShare;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotScreenState;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotSettings;

import org.junit.After;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.android.controller.ActivityController;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.ConscryptMode;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

/**
 * What the series details screen shows (UTB-1255): the series' name, facts and plot, the season buttons, the episode cards with their
 * number, short title and air date and runtime line, the "Episode details" block of the selected episode under those pickers, and the
 * streams area. The item is handed to the screen the way its own load hands it over; the catalogue address is one nothing listens on, so
 * no test contacts a service.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 33, application = Application.class)
@ConscryptMode(ConscryptMode.Mode.OFF)
public class FilmDetailsActivityTest {
    private static final String SERIES = "tt1000001";
    private static final String CATALOG = "http://127.0.0.1:1";
    private static final long MAR_1 = 1_583_020_800_000L; // 2020-03-01T00:00:00.000Z, the catalogue's midnight UTC
    private static final long APR_2 = 1_585_785_600_000L; // 2020-04-02T00:00:00.000Z

    private ActivityController<FilmDetailsActivity> mController;

    @After
    public void tearDown() {
        if (mController != null) {
            mController.pause().stop().destroy(); // the screen's IO pool shuts down with it
            mController = null;
        }
    }

    /** One series of two seasons: the first episode of season 1 has an https still, a date and a runtime; the third an http one. */
    private static UtubotFilmsCatalog.Item series() {
        return new UtubotFilmsCatalog.Item("series", SERIES, "Harbour Lights", "2020", "", "", "8.6", "45 min",
                "A small port town and the people who keep its lights on.",
                Arrays.asList(
                        new UtubotFilmsCatalog.Episode(1, 1, "Episode 1: Arrival", MAR_1, "The harbour wakes before the ships do.",
                                "", 45, "https://images.example.com/still-1.png"),
                        new UtubotFilmsCatalog.Episode(1, 2, "Episode 2: Low Light", APR_2, "Second night.", "", 65, ""),
                        new UtubotFilmsCatalog.Episode(1, 3, "Episode 3: Signal", 0, "", "", 0, "http://images.example.com/still-3.png"),
                        new UtubotFilmsCatalog.Episode(2, 1, "Episode 1: Tide Line", 0, "", "", 0, "")));
    }

    private FilmDetailsActivity openSeries() throws Exception {
        return openSeries(0, 0);
    }

    /** The same, opened from a card that names an episode (a Continue watching row does) */
    private FilmDetailsActivity openSeries(int season, int episode) throws Exception {
        UtubotSettings settings = UtubotSettings.instance(RuntimeEnvironment.getApplication());
        settings.setFilmsCatalogUrl(CATALOG);
        settings.setFilmsAddonUrl("");
        Intent intent = new Intent(RuntimeEnvironment.getApplication(), FilmDetailsActivity.class);
        intent.putExtra(FilmDetailsActivity.EXTRA_TYPE, "series");
        intent.putExtra(FilmDetailsActivity.EXTRA_ID, SERIES);
        intent.putExtra(UtubotFilmsBrowse.EXTRA_SEASON, season);
        intent.putExtra(UtubotFilmsBrowse.EXTRA_EPISODE, episode);
        mController = Robolectric.buildActivity(FilmDetailsActivity.class, intent);
        FilmDetailsActivity activity = mController.setup().get();
        // the screen's own step from a catalogue answer to its views
        call(activity, "onMeta", UtubotFilmsCatalog.Item.class, series());

        return activity;
    }

    private static void call(Object target, String name) throws Exception {
        java.lang.reflect.Method method = target.getClass().getDeclaredMethod(name);
        method.setAccessible(true);
        method.invoke(target);
    }

    private static void call(Object target, String name, Class<?> type, Object value) throws Exception {
        java.lang.reflect.Method method = target.getClass().getDeclaredMethod(name, type);
        method.setAccessible(true);
        method.invoke(target, value);
    }

    private static Object field(Object target, String name) throws Exception {
        java.lang.reflect.Field found = target.getClass().getDeclaredField(name);
        found.setAccessible(true);

        return found.get(target);
    }

    private static void collect(View view, List<View> out) {
        out.add(view);

        if (view instanceof ViewGroup) {
            ViewGroup group = (ViewGroup) view;
            for (int i = 0; i < group.getChildCount(); i++) {
                collect(group.getChildAt(i), out);
            }
        }
    }

    private static List<String> textsOf(View root) {
        List<View> all = new ArrayList<>();
        collect(root, all);
        List<String> texts = new ArrayList<>();

        for (View view : all) {
            if (view instanceof TextView) {
                texts.add(((TextView) view).getText().toString());
            }
        }

        return texts;
    }

    /** One episode card: the frame whose first line is its label ("E1") */
    private static FrameLayout cardOf(View pickers, String label) {
        List<View> all = new ArrayList<>();
        collect(pickers, all);

        for (View found : all) {
            if (!(found instanceof FrameLayout)) {
                continue;
            }

            FrameLayout card = (FrameLayout) found;
            if (card.getChildCount() > 0 && card.getChildAt(0) instanceof LinearLayout) {
                LinearLayout texts = (LinearLayout) card.getChildAt(0);
                if (texts.getChildCount() > 0 && texts.getChildAt(0) instanceof TextView
                        && ((TextView) texts.getChildAt(0)).getText().toString().startsWith(label)) {
                    return card;
                }
            }
        }

        return null;
    }

    /** The still of the details block: the first view of the row under its header, and only when there is one */
    private static ImageView stillOf(View detail) {
        ViewGroup group = (ViewGroup) detail;
        View row = group.getChildCount() > 1 ? group.getChildAt(1) : null;

        return row instanceof LinearLayout && ((LinearLayout) row).getChildCount() > 0
                && ((LinearLayout) row).getChildAt(0) instanceof ImageView ? (ImageView) ((LinearLayout) row).getChildAt(0) : null;
    }

    @Test
    public void aCardThatNamesTheEpisodeOpensThatEpisode() throws Exception {
        FilmDetailsActivity activity = openSeries(1, 2);

        assertTrue("the episode the card named is the one selected",
                textsOf((LinearLayout) field(activity, "mEpisodeDetail")).contains("Low Light"));
    }

    @Test
    public void aCardThatNamesNoEpisodeKeepsTheFirstUnwatchedOne() throws Exception {
        FilmDetailsActivity activity = openSeries(0, 0);

        assertTrue(textsOf((LinearLayout) field(activity, "mEpisodeDetail")).contains("Arrival"));
    }

    @Test
    public void theScreenShowsTheSeriesTheSeasonsTheEpisodesAndTheStreams() throws Exception {
        FilmDetailsActivity activity = openSeries();
        List<String> texts = textsOf((ViewGroup) field(activity, "mContent"));

        assertTrue(texts.contains("Harbour Lights"));
        assertTrue(texts.contains("2020  |  45 min  |  IMDb 8.6"));
        assertTrue(texts.contains("A small port town and the people who keep its lights on."));
        assertTrue(texts.contains("Season 1"));
        assertTrue(texts.contains("Season 2"));
        assertTrue(texts.contains("Episodes"));
        assertTrue(texts.contains("Streams"));
    }

    @Test
    public void everyEpisodeCardCarriesItsNumberShortTitleAndAirDateAndRuntimeLine() throws Exception {
        FilmDetailsActivity activity = openSeries();
        LinearLayout pickers = (LinearLayout) field(activity, "mEpisodeSlot");

        assertEquals("E1", textsOf(cardOf(pickers, "E1")).get(0));
        assertTrue(textsOf(cardOf(pickers, "E1")).containsAll(Arrays.asList("Arrival", "Mar 1, 2020  |  45 min")));
        assertTrue(textsOf(cardOf(pickers, "E2")).containsAll(Arrays.asList("Low Light", "Apr 2, 2020  |  65 min")));

        List<String> third = textsOf(cardOf(pickers, "E3"));
        assertEquals("a card with no date and no runtime has only its two lines", 2, third.size());
        assertTrue(third.containsAll(Arrays.asList("E3", "Signal")));
    }

    @Test
    public void aWatchedEpisodeCardCarriesItsMark() throws Exception {
        FilmDetailsActivity activity = openSeries();
        UtubotFilmsProgress progress = (UtubotFilmsProgress) field(activity, "mProgress");
        progress.save(SERIES + ":1:2", "series", SERIES, "Low Light", "", 1, 2, 100, 100, System.currentTimeMillis());
        call(activity, "buildEpisodePickers");

        assertTrue(textsOf(cardOf((LinearLayout) field(activity, "mEpisodeSlot"), "E2")).get(0).startsWith("E2"));
        assertTrue(textsOf(cardOf((LinearLayout) field(activity, "mEpisodeSlot"), "E2")).get(0).contains("\u2713"));
    }

    @Test
    public void theDetailsBlockOfTheSelectedEpisodeSitsUnderTheEpisodePickers() throws Exception {
        FilmDetailsActivity activity = openSeries();
        ViewGroup content = (ViewGroup) field(activity, "mContent");
        List<String> texts = textsOf((ViewGroup) field(activity, "mEpisodeDetail"));

        assertTrue("the docs put the block under the pickers", content.indexOfChild((View) field(activity, "mEpisodeSlot"))
                < content.indexOfChild((View) field(activity, "mEpisodeDetail")));
        assertTrue(texts.contains("Episode details"));
        assertTrue(texts.contains("Arrival"));
        assertTrue(texts.contains("Mar 1, 2020  |  45 min"));
        assertTrue(texts.contains("The harbour wakes before the ships do."));
    }

    @Test
    public void theStillIsLoadedOnlyFromAnHttpsAddress() throws Exception {
        FilmDetailsActivity activity = openSeries();
        assertNotNull("the https still of the first episode", stillOf((ViewGroup) field(activity, "mEpisodeDetail")));

        cardOf((LinearLayout) field(activity, "mEpisodeSlot"), "E3").performClick();
        LinearLayout detail = (LinearLayout) field(activity, "mEpisodeDetail");

        assertTrue(textsOf(detail).contains("Signal"));
        assertNull("the http still of the third episode", stillOf(detail));
    }

    @Test
    public void selectingAnotherEpisodeCardRefreshesTheDetailsBlock() throws Exception {
        FilmDetailsActivity activity = openSeries();
        cardOf((LinearLayout) field(activity, "mEpisodeSlot"), "E2").performClick();

        List<String> texts = textsOf((LinearLayout) field(activity, "mEpisodeDetail"));

        assertTrue(texts.contains("Low Light"));
        assertTrue(texts.contains("Apr 2, 2020  |  65 min"));
        assertTrue(texts.contains("Second night."));
    }

    @Test
    public void theOpenSeriesReportsItsTitleYearSeasonAndEpisode() throws Exception {
        openSeries();

        UtubotScreenState.Detail detail = UtubotScreenShare.snapshot().extras.detail;

        assertNotNull(detail);
        assertEquals("Harbour Lights", detail.title);
        assertEquals("2020", detail.year);
        assertEquals(1, detail.season);
        assertEquals(1, detail.episode);
    }

    @Test
    public void pickingAnotherEpisodeReportsTheNewEpisode() throws Exception {
        FilmDetailsActivity activity = openSeries();

        cardOf((LinearLayout) field(activity, "mEpisodeSlot"), "E2").performClick();

        UtubotScreenState.Detail detail = UtubotScreenShare.snapshot().extras.detail;

        assertNotNull(detail);
        assertEquals("Harbour Lights", detail.title);
        assertEquals(1, detail.season);
        assertEquals(2, detail.episode);
    }

    @Test
    public void pausingThePageClearsTheDetail() throws Exception {
        openSeries();
        assertNotNull(UtubotScreenShare.snapshot().extras.detail);

        mController.pause();

        assertNull(UtubotScreenShare.snapshot().extras.detail);
    }

    @Test
    public void aScreenKindReportedAfterTheResumeDoesNotClearTheDetail() throws Exception {
        openSeries();

        UtubotScreenShare.setScreen(UtubotScreenState.OTHER);

        UtubotScreenState.Detail detail = UtubotScreenShare.snapshot().extras.detail;

        assertNotNull("the kind the app's hook reports lands after the resume of the page", detail);
        assertEquals("Harbour Lights", detail.title);
    }
}