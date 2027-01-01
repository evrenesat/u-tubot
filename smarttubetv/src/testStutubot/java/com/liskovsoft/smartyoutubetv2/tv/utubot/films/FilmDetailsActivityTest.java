package com.liskovsoft.smartyoutubetv2.tv.utubot.films;

import android.app.Application;
import android.content.Context;
import android.content.Intent;
import android.view.KeyEvent;
import android.view.View;
import android.view.ViewGroup;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;

import com.liskovsoft.smartyoutubetv2.common.app.presenters.PlaybackPresenter;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmStates;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsBrowse;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsCatalog;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsProgress;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotRealDebridClient;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotScreenShare;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotScreenState;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotSettings;

import org.json.JSONObject;

import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.android.controller.ActivityController;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.ConscryptMode;
import org.robolectric.shadows.ShadowLog;
import org.robolectric.shadows.ShadowLooper;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.InetAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;
import java.util.concurrent.CopyOnWriteArrayList;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertSame;
import static org.junit.Assert.assertTrue;

/**
 * What the series details screen shows (UTB-1255): the series' name, facts and plot, the season buttons, the episode cards with their
 * number, short title and air date and runtime line, the selected episode in the header beside the poster, the series block under the
 * streams, and the streams area. The item is handed to the screen the way its own load hands it over; the catalogue address is one nothing listens on, so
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
    private static final String STREAMS = "{\"streams\":["
            + "{\"name\":\"Torrentio [RD+] 1080p\",\"url\":\"http://127.0.0.1:1/one.mkv\"},"
            + "{\"name\":\"Torrentio [RD+] 720p\",\"url\":\"http://127.0.0.1:1/two.mkv\"},"
            + "{\"name\":\"Torrentio [RD+] 480p\",\"url\":\"http://127.0.0.1:1/three.mkv\"}]}";

    private ActivityController<FilmDetailsActivity> mController;
    private LocalServer mAddonServer;
    private LocalServer mBackendServer;

    @Before
    public void setUp() {
        Context context = RuntimeEnvironment.getApplication();
        for (String prefs : new String[]{"utubot_film_states", "utubot_films_progress", "utubot_films_episodes",
                "utubot_films_episode_times"}) {
            context.getSharedPreferences(prefs, Context.MODE_PRIVATE).edit().clear().commit();
        }

        UtubotSettings settings = UtubotSettings.instance(context);
        settings.setUrl("");
        settings.setToken("");
        settings.setFilmsAddonUrl("");
    }

    @After
    public void tearDown() {
        if (mController != null) {
            mController.pause().stop().destroy(); // the screen's IO pool shuts down with it
            mController = null;
        }

        if (mAddonServer != null) {
            mAddonServer.close();
            mAddonServer = null;
        }

        if (mBackendServer != null) {
            mBackendServer.close();
            mBackendServer = null;
        }
    }

    /** One series of two seasons: the first episode of season 1 has an https still, a date and a runtime; the third an http one;
     * the second season's second episode has not aired yet. */
    private static UtubotFilmsCatalog.Item series() {
        return new UtubotFilmsCatalog.Item("series", SERIES, "Harbour Lights", "2020", "", "", "8.6", "45 min",
                "A small port town and the people who keep its lights on.",
                Arrays.asList(
                        new UtubotFilmsCatalog.Episode(1, 1, "Episode 1: Arrival", MAR_1, "The harbour wakes before the ships do.",
                                "", 45, "https://images.example.com/still-1.png"),
                        new UtubotFilmsCatalog.Episode(1, 2, "Episode 2: Low Light", APR_2, "Second night.", "", 65, ""),
                        new UtubotFilmsCatalog.Episode(1, 3, "Episode 3: Signal", 0, "", "", 0, "http://images.example.com/still-3.png"),
                        new UtubotFilmsCatalog.Episode(2, 1, "Episode 1: Tide Line", 0, "", "", 0, ""),
                        new UtubotFilmsCatalog.Episode(2, 2, "Episode 2: Harbour", Long.MAX_VALUE, "", "", 0, "")));
    }

    /** The same series with a fourth episode in season 1, where a Next in the player can land */
    private static UtubotFilmsCatalog.Item seriesWithFourthEpisode() {
        List<UtubotFilmsCatalog.Episode> episodes = new ArrayList<>(series().episodes);
        episodes.add(new UtubotFilmsCatalog.Episode(1, 4, "Episode 4: Beacon", 0, "Fourth night.", "", 50, ""));

        return new UtubotFilmsCatalog.Item("series", SERIES, "Harbour Lights", "2020", "", "", "8.6", "45 min",
                "A small port town and the people who keep its lights on.", episodes);
    }

    private FilmDetailsActivity openSeries() throws Exception {
        return openSeries(0, 0);
    }

    /** The same, opened from a card that names an episode (a Continue watching row does) */
    private FilmDetailsActivity openSeries(int season, int episode) throws Exception {
        return openSeries(series(), season, episode);
    }

    private FilmDetailsActivity openSeries(UtubotFilmsCatalog.Item item, int season, int episode) throws Exception {
        UtubotSettings settings = UtubotSettings.instance(RuntimeEnvironment.getApplication());
        settings.setFilmsCatalogUrl(CATALOG);
        settings.setFilmsAddonUrl(mAddonServer == null ? "" : mAddonServer.url());
        Intent intent = new Intent(RuntimeEnvironment.getApplication(), FilmDetailsActivity.class);
        intent.putExtra(FilmDetailsActivity.EXTRA_TYPE, "series");
        intent.putExtra(FilmDetailsActivity.EXTRA_ID, SERIES);
        intent.putExtra(UtubotFilmsBrowse.EXTRA_SEASON, season);
        intent.putExtra(UtubotFilmsBrowse.EXTRA_EPISODE, episode);
        mController = Robolectric.buildActivity(FilmDetailsActivity.class, intent);
        FilmDetailsActivity activity = mController.setup().get();
        ShadowLog.reset();
        // the screen's own step from a catalogue answer to its views
        call(activity, "onMeta", UtubotFilmsCatalog.Item.class, item);

        return activity;
    }

    private FilmDetailsActivity openMovie() throws Exception {
        UtubotSettings settings = UtubotSettings.instance(RuntimeEnvironment.getApplication());
        settings.setFilmsCatalogUrl(CATALOG);
        settings.setFilmsAddonUrl(mAddonServer == null ? "" : mAddonServer.url());
        Intent intent = new Intent(RuntimeEnvironment.getApplication(), FilmDetailsActivity.class);
        intent.putExtra(FilmDetailsActivity.EXTRA_TYPE, "movie");
        intent.putExtra(FilmDetailsActivity.EXTRA_ID, "tt2000002");
        mController = Robolectric.buildActivity(FilmDetailsActivity.class, intent);
        FilmDetailsActivity activity = mController.setup().get();
        ShadowLog.reset();
        UtubotFilmsCatalog.Item movie = new UtubotFilmsCatalog.Item("movie", "tt2000002", "The Last Harbour", "2021", "", "", "7.9", "120 min",
                "A film of the port.", Collections.emptyList());
        call(activity, "onMeta", UtubotFilmsCatalog.Item.class, movie);

        return activity;
    }

    private static void mark(UtubotFilmsCatalog.Item item, int season, int episode) {
        UtubotFilmStates states = new UtubotFilmStates(RuntimeEnvironment.getApplication());
        states.set(item.id, item.id + ":" + season + ":" + episode, UtubotFilmStates.WATCHED, true, "series", item.name, "", 1);
    }

    private static void mark(int season, int episode) {
        mark(series(), season, episode);
    }

    private static void progress(int season, int episode, long positionMs, long durationMs, long updatedAt) {
        new UtubotFilmsProgress(RuntimeEnvironment.getApplication()).save(SERIES + ":" + season + ":" + episode, "series", SERIES,
                "Episode " + episode, "", season, episode, positionMs, durationMs, updatedAt);
    }

    private static String pickLog() {
        for (ShadowLog.LogItem item : ShadowLog.getLogsForTag("UtubotFilmDetails")) {
            if (item.msg.startsWith("pick: ")) {
                return item.msg;
            }
        }

        return null;
    }

    /** One cached stream so the Play label has something it would play, without contacting a service */
    private static void setCachedStream(FilmDetailsActivity activity) throws Exception {
        java.lang.reflect.Field streams = activity.getClass().getDeclaredField("mStreams");
        streams.setAccessible(true);
        streams.set(activity, new ArrayList<>(Collections.singletonList(
                new UtubotRealDebridClient.Stream("1080p", "http://127.0.0.1:1/stream", 1080, 1_000L))));
    }

    private static boolean isWatched(FilmDetailsActivity activity, UtubotFilmsCatalog.Episode episode) throws Exception {
        java.lang.reflect.Method method = activity.getClass().getDeclaredMethod("isWatched", UtubotFilmsCatalog.Episode.class);
        method.setAccessible(true);

        return (Boolean) method.invoke(activity, episode);
    }

    private static void clickText(View root, String text) {
        List<View> all = new ArrayList<>();
        collect(root, all);

        for (View view : all) {
            if (view instanceof TextView && ((TextView) view).getText().toString().equals(text)) {
                view.performClick();

                return;
            }
        }

        throw new AssertionError("no view says " + text);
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

    private static void awaitPlayEnabled(FilmDetailsActivity activity) throws Exception {
        long deadline = System.currentTimeMillis() + 8_000;

        while (System.currentTimeMillis() < deadline) {
            ShadowLooper.idleMainLooper();

            if (((TextView) field(activity, "mPlay")).isEnabled()) {
                return;
            }

            Thread.sleep(20);
        }

        throw new AssertionError("the streams did not arrive");
    }

    private static void awaitVideo() throws Exception {
        PlaybackPresenter presenter = PlaybackPresenter.instance(RuntimeEnvironment.getApplication());
        long deadline = System.currentTimeMillis() + 8_000;

        while (System.currentTimeMillis() < deadline) {
            ShadowLooper.idleMainLooper();

            if (presenter.getVideo() != null) {
                return;
            }

            Thread.sleep(20);
        }

        throw new AssertionError("the player did not open");
    }

    private static void clearVideo() throws Exception {
        java.lang.reflect.Field video = PlaybackPresenter.class.getDeclaredField("mVideo");
        video.setAccessible(true);
        video.set(PlaybackPresenter.instance(RuntimeEnvironment.getApplication()), null);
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

    /** The still of the episode header: the first image in it, and only when there is one */
    private static ImageView stillOf(View header) {
        List<View> all = new ArrayList<>();
        collect(header, all);

        for (View view : all) {
            if (view instanceof ImageView) {
                return (ImageView) view;
            }
        }

        return null;
    }

    private static boolean hasText(View root, String part) {
        for (String text : textsOf(root)) {
            if (text.contains(part)) {
                return true;
            }
        }

        return false;
    }

    /** The child index of the first TextView of a header whose text contains {@code part}, -1 when there is none */
    private static int indexOfText(LinearLayout parent, String part) {
        for (int i = 0; i < parent.getChildCount(); i++) {
            View child = parent.getChildAt(i);

            if (child instanceof TextView && ((TextView) child).getText().toString().contains(part)) {
                return i;
            }
        }

        return -1;
    }

    private static void awaitEpisodeDetails(FilmDetailsActivity activity) throws Exception {
        long deadline = System.currentTimeMillis() + 8_000;

        while (System.currentTimeMillis() < deadline) {
            ShadowLooper.idleMainLooper();

            if ((Boolean) field(activity, "mEpisodeDetailsDone")) {
                return;
            }

            Thread.sleep(20);
        }

        throw new AssertionError("the episode details did not arrive");
    }

    private static void sleep(long ms) {
        try {
            Thread.sleep(ms);
        } catch (InterruptedException ignored) {
        }
    }

    /** The server's episode-list answer for one episode: the selected episode carries the given synopsis, score, source and guest stars */
    private static String episodeAnswer(int season, int episode, String name, String synopsis, String scoreJson, String source,
                                        String guestsJson) {
        return "{\"title_id\":\"" + SERIES + "\",\"fetched_ms\":1,\"ok_ms\":1,\"episode_count\":1,\"error\":\"\","
                + "\"episodes\":[{\"season\":" + season + ",\"episode\":" + episode + ",\"name\":\"" + name + "\","
                + "\"released_ms\":" + MAR_1 + ",\"synopsis\":\"" + synopsis + "\",\"imdb_id\":\"\",\"runtime_min\":45,\"still\":\"\","
                + "\"score\":" + scoreJson + ",\"score_source\":\"" + source + "\",\"votes\":null,\"guest_stars\":" + guestsJson
                + "}],\"cast\":[]}";
    }

    private static String sevenGuestStars() {
        StringBuilder list = new StringBuilder("[");

        for (int i = 1; i <= 7; i++) {
            if (i > 1) {
                list.append(",");
            }

            list.append("{\"name\":\"Guest ").append(i).append("\",\"role\":\"Role ").append(i).append("\"}");
        }

        return list.append("]").toString();
    }

    @Test
    public void aCardThatNamesTheEpisodeOpensThatEpisode() throws Exception {
        FilmDetailsActivity activity = openSeries(1, 2);

        assertTrue("the episode the card named is the one selected",
                hasText((View) field(activity, "mEpisodeHeader"), "Low Light"));
        assertEquals("pick: tt1000001 S01E02 reason=card", pickLog());
    }

    @Test
    public void nothingKnownOpensTheFirstAiredEpisode() throws Exception {
        FilmDetailsActivity activity = openSeries(0, 0);

        assertTrue(hasText((View) field(activity, "mEpisodeHeader"), "Arrival"));
        assertEquals("pick: tt1000001 S01E01 reason=first", pickLog());
    }

    @Test
    public void aCardEpisodeNotInTheListFallsToTheMarks() throws Exception {
        mark(1, 2);
        FilmDetailsActivity activity = openSeries(9, 9);

        assertTrue(hasText((View) field(activity, "mEpisodeHeader"), "Signal"));
        assertEquals("pick: tt1000001 S01E03 reason=after_marks", pickLog());
    }

    @Test
    public void aFinishedCardEpisodeOpensTheNextUnfinishedEpisode() throws Exception {
        mark(1, 2);
        FilmDetailsActivity activity = openSeries(1, 2);

        assertTrue(hasText((View) field(activity, "mEpisodeHeader"), "Signal"));
        assertEquals("pick: tt1000001 S01E03 reason=card_finished_next", pickLog());
    }

    @Test
    public void theNewestStartedRowOpensThatEpisode() throws Exception {
        progress(1, 2, 30_000, 60_000, 200);
        FilmDetailsActivity activity = openSeries();

        assertTrue(hasText((View) field(activity, "mEpisodeHeader"), "Low Light"));
        assertEquals("pick: tt1000001 S01E02 reason=resume", pickLog());
    }

    @Test
    public void aFinishedRowAtTheLastEpisodeOfASeasonOpensTheNextSeason() throws Exception {
        progress(1, 3, 60_000, 60_000, 100);
        FilmDetailsActivity activity = openSeries();

        assertTrue(hasText((View) field(activity, "mEpisodeHeader"), "Tide Line"));
        assertEquals("pick: tt1000001 S02E01 reason=next", pickLog());
    }

    @Test
    public void whenTheNextEpisodeHasNotAiredTheFinishedAnchorStays() throws Exception {
        progress(2, 1, 60_000, 60_000, 100);
        FilmDetailsActivity activity = openSeries();

        assertTrue(hasText((View) field(activity, "mEpisodeHeader"), "Tide Line"));
        assertEquals("pick: tt1000001 S02E01 reason=finished_last", pickLog());
    }

    @Test
    public void marksOnlyOpenAfterTheLastMarkedEpisode() throws Exception {
        mark(1, 1);
        mark(1, 2);
        FilmDetailsActivity activity = openSeries();

        assertTrue(hasText((View) field(activity, "mEpisodeHeader"), "Signal"));
        assertEquals("pick: tt1000001 S01E03 reason=after_marks", pickLog());
    }

    @Test
    public void rowsOlderThanMarksDoNotDecideTheEpisode() throws Exception {
        progress(1, 1, 10_000, 60_000, 500);
        mark(1, 2);
        FilmDetailsActivity activity = openSeries();

        assertTrue(hasText((View) field(activity, "mEpisodeHeader"), "Signal"));
        assertEquals("pick: tt1000001 S01E03 reason=after_marks", pickLog());
    }

    @Test
    public void everyEpisodeFinishedStaysOnTheLastFinishedAnchor() throws Exception {
        for (int season = 1; season <= 2; season++) {
            for (int episode = 1; episode <= (season == 1 ? 3 : 2); episode++) {
                mark(season, episode);
            }
        }
        FilmDetailsActivity activity = openSeries();

        assertTrue(hasText((View) field(activity, "mEpisodeHeader"), "Harbour"));
        assertEquals("pick: tt1000001 S02E02 reason=finished_last", pickLog());
    }

    @Test
    public void anEmptyListLeavesNoEpisode() throws Exception {
        UtubotFilmsCatalog.Item empty = new UtubotFilmsCatalog.Item("series", SERIES, "Harbour Lights", "2020", "", "", "8.6", "45 min",
                "A small port town and the people who keep its lights on.", Collections.emptyList());
        FilmDetailsActivity activity = openSeries(empty, 0, 0);

        assertNull(field(activity, "mEpisode"));
        assertTrue(textsOf((LinearLayout) field(activity, "mEpisodeHeader")).contains("Harbour Lights"));
        assertFalse(hasText((View) field(activity, "mEpisodeHeader"), "S1 E1"));
        assertNull(pickLog());
    }

    @Test
    public void aWatchedMarkTicksTheEpisodeCardAndCountsAsWatched() throws Exception {
        mark(1, 2);
        FilmDetailsActivity activity = openSeries();

        assertTrue(textsOf(cardOf((LinearLayout) field(activity, "mEpisodeSlot"), "E2")).get(0).contains("\u2713"));
        assertTrue(isWatched(activity, series().episodes.get(1)));
        assertTrue("the unmarked first episode is not watched", !isWatched(activity, series().episodes.get(0)));
    }

    @Test
    public void selectingASeasonOpensTheEpisodeYouAreAtInIt() throws Exception {
        progress(2, 2, 30_000, 60_000, 100);
        FilmDetailsActivity activity = openSeries(1, 2);

        assertTrue(hasText((View) field(activity, "mEpisodeHeader"), "Low Light"));

        clickText((View) field(activity, "mSeasonSlot"), "Season 2");

        assertTrue(hasText((View) field(activity, "mEpisodeHeader"), "Harbour"));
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
        View header = (View) field(activity, "mEpisodeHeader");
        List<String> texts = textsOf((ViewGroup) header);

        assertTrue("the episode header is beside the poster above the pickers",
                content.indexOfChild((View) header.getParent()) < content.indexOfChild((View) field(activity, "mEpisodeSlot")));
        assertFalse("the separate Episode details block is gone", texts.contains("Episode details"));
        assertTrue(texts.contains("Harbour Lights"));
        assertTrue(texts.contains("S1 E1 · Arrival"));
        assertTrue(texts.contains("Mar 1, 2020  |  45 min"));
        assertTrue(texts.contains("The harbour wakes before the ships do."));
    }

    @Test
    public void theStillIsLoadedOnlyFromAnHttpsAddress() throws Exception {
        FilmDetailsActivity activity = openSeries();
        assertNotNull("the https still of the first episode", stillOf((View) field(activity, "mEpisodeHeader")));

        cardOf((LinearLayout) field(activity, "mEpisodeSlot"), "E3").performClick();
        LinearLayout header = (LinearLayout) field(activity, "mEpisodeHeader");

        assertTrue(hasText(header, "Signal"));
        assertNull("the http still of the third episode", stillOf(header));
    }

    @Test
    public void selectingAnotherEpisodeCardRefreshesTheDetailsBlock() throws Exception {
        FilmDetailsActivity activity = openSeries();
        cardOf((LinearLayout) field(activity, "mEpisodeSlot"), "E2").performClick();

        List<String> texts = textsOf((LinearLayout) field(activity, "mEpisodeHeader"));

        assertTrue(texts.contains("S1 E2 · Low Light"));
        assertTrue(texts.contains("Apr 2, 2020  |  65 min"));
        assertTrue(texts.contains("Second night."));
    }

    @Test
    public void theHeaderNamesTheSeasonTheEpisodeAndItsName() throws Exception {
        FilmDetailsActivity activity = openSeries(2, 1);
        List<String> texts = textsOf((LinearLayout) field(activity, "mEpisodeHeader"));

        assertTrue(texts.contains("Harbour Lights"));
        assertTrue(texts.contains("S2 E1 · Tide Line"));
    }

    @Test
    public void anEpisodeWithoutADescriptionShowsThePlainLine() throws Exception {
        FilmDetailsActivity activity = openSeries();
        cardOf((LinearLayout) field(activity, "mEpisodeSlot"), "E3").performClick();

        assertTrue(textsOf((LinearLayout) field(activity, "mEpisodeHeader"))
                .contains("No description for this episode in the catalogue."));
    }

    @Test
    public void theSeriesBlockListsCastAndGenresFromTheCatalogueAnswer() throws Exception {
        JSONObject meta = new JSONObject("{\"id\":\"tt1000001\",\"type\":\"series\",\"name\":\"Harbour Lights\","
                + "\"releaseInfo\":\"2020\",\"runtime\":\"45 min\",\"imdbRating\":\"8.6\","
                + "\"description\":\"A small port town and the people who keep its lights on.\","
                + "\"genres\":[\"Drama\",\"Adventure\"],"
                + "\"cast\":[\"Alice\",\"Bob\",\"Carol\",\"Dan\",\"Eve\",\"Frank\",\"Grace\",\"Heidi\",\"Ivan\",\"Judy\"],"
                + "\"director\":[\"Dana\"],\"writer\":[\"Wren\"],\"videos\":["
                + "{\"season\":1,\"episode\":1,\"title\":\"Episode 1: Arrival\"}]}");
        mAddonServer = new LocalServer(path -> "{\"meta\":" + meta + "}");
        UtubotFilmsCatalog.Item item = new UtubotFilmsCatalog(mAddonServer.url()).meta("series", SERIES);
        FilmDetailsActivity activity = openSeries(item, 0, 0);
        List<String> texts = textsOf((LinearLayout) field(activity, "mSeriesBlock"));

        assertTrue(texts.contains("Series"));
        assertTrue(texts.contains("2020  |  45 min  |  IMDb 8.6"));
        assertTrue(texts.contains("A small port town and the people who keep its lights on."));
        assertTrue(texts.contains("Cast: Alice, Bob, Carol, Dan, Eve, Frank, Grace, Heidi"));
        assertTrue(texts.contains("Genres: Drama, Adventure"));
        assertTrue(texts.contains("Director: Dana"));
    }

    @Test
    public void theSeriesBlockShowsNoCastOrGenresLineWhenTheCatalogueHasNone() throws Exception {
        FilmDetailsActivity activity = openSeries();
        List<String> texts = textsOf((LinearLayout) field(activity, "mSeriesBlock"));

        assertTrue(texts.contains("Series"));
        assertFalse("no cast line without cast", hasText((View) field(activity, "mSeriesBlock"), "Cast:"));
        assertFalse("no genres line without genres", hasText((View) field(activity, "mSeriesBlock"), "Genres:"));
        assertFalse("no director line without director", hasText((View) field(activity, "mSeriesBlock"), "Director:"));
    }

    @Test
    public void theSeriesInfoButtonMovesTheFocusToTheSeriesBlock() throws Exception {
        FilmDetailsActivity activity = openSeries();
        mController.visible();
        ShadowLooper.idleMainLooper();

        clickText((View) field(activity, "mContent"), "Series info");
        ShadowLooper.idleMainLooper();

        assertTrue(((View) field(activity, "mSeriesBlock")).isFocused());
    }

    @Test
    public void aFilmKeepsItsOwnPage() throws Exception {
        FilmDetailsActivity activity = openMovie();
        List<String> texts = textsOf((ViewGroup) field(activity, "mContent"));

        assertTrue(texts.contains("The Last Harbour"));
        assertTrue(texts.contains("2021  |  120 min  |  IMDb 7.9"));
        assertTrue(texts.contains("A film of the port."));
        assertTrue(texts.contains("Streams"));
        assertFalse(texts.contains("Series"));
        assertFalse(texts.contains("Series info"));
        assertFalse(hasText((View) field(activity, "mContent"), "Cast:"));
        assertNull(field(activity, "mSeriesBlock"));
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

    @Test
    public void aFinishedEpisodeOnResumeSelectsTheNextEpisodeAndThePlayLabelNamesIt() throws Exception {
        FilmDetailsActivity activity = openSeries(1, 2);
        assertTrue(hasText((View) field(activity, "mEpisodeHeader"), "Low Light"));

        progress(1, 2, 60_000, 60_000, 200);
        mController.pause().resume();

        assertTrue(hasText((View) field(activity, "mEpisodeHeader"), "Signal"));
        UtubotFilmsCatalog.Episode selected = (UtubotFilmsCatalog.Episode) field(activity, "mEpisode");
        assertEquals(1, selected.season);
        assertEquals(3, selected.number);
        assertEquals(1, field(activity, "mSeason"));

        setCachedStream(activity);
        call(activity, "updatePlayLabel");
        assertEquals("▶  Play S1 E3", ((TextView) field(activity, "mPlay")).getText().toString());
    }

    @Test
    public void anEpisodeStartedElsewhereOnResumeSelectsItAndThePlayLabelReadsResume() throws Exception {
        FilmDetailsActivity activity = openSeries(seriesWithFourthEpisode(), 1, 2);
        assertTrue(hasText((View) field(activity, "mEpisodeHeader"), "Low Light"));

        progress(1, 4, 600_000, 3_600_000, 200);
        mController.pause().resume();

        assertTrue(hasText((View) field(activity, "mEpisodeHeader"), "Beacon"));
        UtubotFilmsCatalog.Episode selected = (UtubotFilmsCatalog.Episode) field(activity, "mEpisode");
        assertEquals(1, selected.season);
        assertEquals(4, selected.number);
        assertEquals(1, field(activity, "mSeason"));

        setCachedStream(activity);
        call(activity, "updatePlayLabel");
        String label = ((TextView) field(activity, "mPlay")).getText().toString();
        assertTrue(label.contains("Resume S1 E4"));
        assertTrue(label.contains("10:00"));
    }

    @Test
    public void aResumeWithNoProgressChangeKeepsAHandPickedEpisode() throws Exception {
        FilmDetailsActivity activity = openSeries();
        cardOf((LinearLayout) field(activity, "mEpisodeSlot"), "E3").performClick();
        assertTrue(hasText((View) field(activity, "mEpisodeHeader"), "Signal"));

        mController.pause().resume();

        assertTrue(hasText((View) field(activity, "mEpisodeHeader"), "Signal"));
        UtubotFilmsCatalog.Episode selected = (UtubotFilmsCatalog.Episode) field(activity, "mEpisode");
        assertEquals(1, selected.season);
        assertEquals(3, selected.number);
    }

    @Test
    public void aPressOnTheOpenSeasonKeepsTheSelectedEpisode() throws Exception {
        FilmDetailsActivity activity = openSeries(1, 2);
        assertTrue(hasText((View) field(activity, "mEpisodeHeader"), "Low Light"));

        clickText((View) field(activity, "mSeasonSlot"), "Season 1");

        assertTrue(hasText((View) field(activity, "mEpisodeHeader"), "Low Light"));
        UtubotFilmsCatalog.Episode selected = (UtubotFilmsCatalog.Episode) field(activity, "mEpisode");
        assertEquals(1, selected.season);
        assertEquals(2, selected.number);
        assertEquals(1, field(activity, "mSeason"));
    }

    @Test
    public void aPressOnAnotherSeasonWithAStartedEpisodeSelectsThatEpisode() throws Exception {
        progress(2, 2, 30_000, 60_000, 100);
        FilmDetailsActivity activity = openSeries(1, 2);
        assertTrue(hasText((View) field(activity, "mEpisodeHeader"), "Low Light"));

        clickText((View) field(activity, "mSeasonSlot"), "Season 2");

        assertTrue(hasText((View) field(activity, "mEpisodeHeader"), "Harbour"));
        UtubotFilmsCatalog.Episode selected = (UtubotFilmsCatalog.Episode) field(activity, "mEpisode");
        assertEquals(2, selected.season);
        assertEquals(2, selected.number);
        assertEquals(2, field(activity, "mSeason"));
    }

    @Test
    public void firstSeriesViewFocusesPlayWhenStreamsArrive() throws Exception {
        FilmDetailsActivity activity = openSeries();
        mController.visible();
        setCachedStream(activity);
        call(activity, "onStreams", List.class, field(activity, "mStreams"));
        ShadowLooper.idleMainLooper();

        assertTrue(((TextView) field(activity, "mPlay")).isFocused());
    }

    @Test
    public void aKeyPressBeforeStreamsKeepsTheFocus() throws Exception {
        FilmDetailsActivity activity = openSeries();
        mController.visible();
        ShadowLooper.idleMainLooper();
        cardOf((LinearLayout) field(activity, "mEpisodeSlot"), "E1").requestFocus();
        activity.dispatchKeyEvent(new KeyEvent(KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_DPAD_RIGHT));
        View focused = activity.getCurrentFocus();
        setCachedStream(activity);
        call(activity, "onStreams", List.class, field(activity, "mStreams"));
        ShadowLooper.idleMainLooper();

        assertSame(focused, activity.getCurrentFocus());
        assertFalse(((TextView) field(activity, "mPlay")).isFocused());
    }

    @Test
    public void aMovieFocusesPlayWhenStreamsArriveEvenAfterAKeyPress() throws Exception {
        FilmDetailsActivity activity = openMovie();
        mController.visible();
        ShadowLooper.idleMainLooper();
        activity.dispatchKeyEvent(new KeyEvent(KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_DPAD_RIGHT));
        setCachedStream(activity);
        call(activity, "onStreams", List.class, field(activity, "mStreams"));
        ShadowLooper.idleMainLooper();

        assertTrue(((TextView) field(activity, "mPlay")).isFocused());
    }

    @Test
    public void aSeriesReloadAfterEpisodeSelectionFocusesPlayEvenAfterAKeyPress() throws Exception {
        FilmDetailsActivity activity = openSeries();
        mController.visible();
        ShadowLooper.idleMainLooper();
        cardOf((LinearLayout) field(activity, "mEpisodeSlot"), "E2").performClick();
        activity.dispatchKeyEvent(new KeyEvent(KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_DPAD_RIGHT));
        setCachedStream(activity);
        call(activity, "onStreams", List.class, field(activity, "mStreams"));
        ShadowLooper.idleMainLooper();

        assertTrue(((TextView) field(activity, "mPlay")).isFocused());
    }

    @Test
    public void loadingStreamsDisablesCuts() throws Exception {
        FilmDetailsActivity activity = openSeries();
        ((TextView) field(activity, "mCuts")).setEnabled(true);
        call(activity, "loadStreams");

        assertFalse(((TextView) field(activity, "mCuts")).isEnabled());
    }

    @Test
    public void theEpisodePageShowsTheScoreWithItsSourceAndTheGuestStars() throws Exception {
        mBackendServer = new LocalServer(path -> {
            if (path.startsWith("/v1/films/episodes/")) {
                sleep(200);
                return episodeAnswer(1, 1, "Episode 1: Arrival", "The harbour wakes before the ships do.",
                        "8.4", "IMDb", sevenGuestStars());
            }

            return "{\"enabled\":false,\"items\":[]}";
        });
        UtubotSettings settings = UtubotSettings.instance(RuntimeEnvironment.getApplication());
        settings.setUrl(mBackendServer.url());
        settings.setToken("test");
        FilmDetailsActivity activity = openSeries();
        mController.visible();
        ShadowLooper.idleMainLooper();
        setCachedStream(activity);
        call(activity, "onStreams", List.class, field(activity, "mStreams"));
        ShadowLooper.idleMainLooper();
        TextView play = (TextView) field(activity, "mPlay");
        TextView cuts = (TextView) field(activity, "mCuts");
        assertTrue(play.isFocused());
        String playText = play.getText().toString();
        boolean cutsEnabled = cuts.isEnabled();

        awaitEpisodeDetails(activity);
        ShadowLooper.idleMainLooper();

        LinearLayout header = (LinearLayout) field(activity, "mEpisodeHeader");
        List<String> texts = textsOf(header);
        assertTrue(texts.contains("IMDb 8.4"));
        assertTrue(texts.contains("Guest stars: Guest 1 (Role 1), Guest 2 (Role 2), Guest 3 (Role 3), Guest 4 (Role 4), "
                + "Guest 5 (Role 5), Guest 6 (Role 6)"));
        assertFalse("the seventh guest star is left out", hasText(header, "Guest 7"));
        int titleIndex = indexOfText(header, "S1 E1 · Arrival");
        int scoreIndex = indexOfText(header, "IMDb 8.4");
        int descriptionIndex = indexOfText(header, "The harbour wakes before the ships do.");
        int guestsIndex = indexOfText(header, "Guest stars:");
        assertTrue("the score is under the title line", scoreIndex > titleIndex && scoreIndex < descriptionIndex);
        assertTrue("the guest stars are under the description", guestsIndex > descriptionIndex);
        assertTrue("the arriving details leave the focus alone", play.isFocused());
        assertEquals("the arriving details leave the Play label alone", playText, play.getText().toString());
        assertEquals("the arriving details leave Cuts alone", cutsEnabled, cuts.isEnabled());
    }

    @Test
    public void aMissingEpisodeScoreAndGuestStarsShowNothing() throws Exception {
        mBackendServer = new LocalServer(path -> {
            if (path.startsWith("/v1/films/episodes/")) {
                return episodeAnswer(1, 1, "Episode 1: Arrival", "", "null", "", "[]");
            }

            return "{\"enabled\":false,\"items\":[]}";
        });
        UtubotSettings settings = UtubotSettings.instance(RuntimeEnvironment.getApplication());
        settings.setUrl(mBackendServer.url());
        settings.setToken("test");
        FilmDetailsActivity activity = openSeries();

        awaitEpisodeDetails(activity);
        ShadowLooper.idleMainLooper();

        LinearLayout header = (LinearLayout) field(activity, "mEpisodeHeader");
        assertFalse("no score line without a score", hasText(header, "IMDb"));
        assertFalse("no guest stars line without guests", hasText(header, "Guest stars:"));
        assertEquals(View.GONE, ((TextView) field(activity, "mEpisodeScore")).getVisibility());
        assertEquals(View.GONE, ((TextView) field(activity, "mEpisodeGuests")).getVisibility());
        assertTrue("the catalogue's own description stays", hasText(header, "The harbour wakes before the ships do."));
    }

    @Test
    public void aFailedServerShowsNothingAndLeavesTheFocusAndButtonsAlone() throws Exception {
        mBackendServer = new LocalServer(path -> {
            if (path.startsWith("/v1/films/episodes/")) {
                sleep(200);
                return "{\"error\":\"boom\"}";
            }

            return "{\"enabled\":false,\"items\":[]}";
        }, 500);
        UtubotSettings settings = UtubotSettings.instance(RuntimeEnvironment.getApplication());
        settings.setUrl(mBackendServer.url());
        settings.setToken("test");
        FilmDetailsActivity activity = openSeries();
        mController.visible();
        ShadowLooper.idleMainLooper();
        setCachedStream(activity);
        call(activity, "onStreams", List.class, field(activity, "mStreams"));
        ShadowLooper.idleMainLooper();
        TextView play = (TextView) field(activity, "mPlay");
        TextView cuts = (TextView) field(activity, "mCuts");
        assertTrue(play.isFocused());
        String playText = play.getText().toString();
        boolean cutsEnabled = cuts.isEnabled();

        awaitEpisodeDetails(activity);
        ShadowLooper.idleMainLooper();

        LinearLayout header = (LinearLayout) field(activity, "mEpisodeHeader");
        assertFalse("no score line when the server fails", hasText(header, "IMDb"));
        assertFalse("no guest stars line when the server fails", hasText(header, "Guest stars:"));
        assertTrue("the catalogue's own description stays", hasText(header, "The harbour wakes before the ships do."));
        assertTrue("a failed server leaves the focus alone", play.isFocused());
        assertEquals("a failed server leaves the Play label alone", playText, play.getText().toString());
        assertEquals("a failed server leaves Cuts alone", cutsEnabled, cuts.isEnabled());
    }

    @Test
    public void theServerSynopsisFillsAnEpisodeTheCatalogueLeftEmpty() throws Exception {
        mBackendServer = new LocalServer(path -> {
            if (path.startsWith("/v1/films/episodes/")) {
                return "{\"title_id\":\"" + SERIES + "\",\"fetched_ms\":1,\"ok_ms\":1,\"episode_count\":2,\"error\":\"\","
                        + "\"episodes\":["
                        + "{\"season\":1,\"episode\":1,\"name\":\"Episode 1: Arrival\",\"released_ms\":" + MAR_1
                        + ",\"synopsis\":\"\",\"imdb_id\":\"\",\"runtime_min\":45,\"still\":\"\",\"score\":null,"
                        + "\"score_source\":\"\",\"votes\":null,\"guest_stars\":[]},"
                        + "{\"season\":1,\"episode\":3,\"name\":\"Episode 3: Signal\",\"released_ms\":0,"
                        + "\"synopsis\":\"Signal reaches the harbour.\",\"imdb_id\":\"\",\"runtime_min\":0,\"still\":\"\","
                        + "\"score\":null,\"score_source\":\"\",\"votes\":null,\"guest_stars\":[]}],\"cast\":[]}";
            }

            return "{\"enabled\":false,\"items\":[]}";
        });
        UtubotSettings settings = UtubotSettings.instance(RuntimeEnvironment.getApplication());
        settings.setUrl(mBackendServer.url());
        settings.setToken("test");
        FilmDetailsActivity activity = openSeries();
        awaitEpisodeDetails(activity);
        cardOf((LinearLayout) field(activity, "mEpisodeSlot"), "E3").performClick();
        awaitEpisodeDetails(activity);
        ShadowLooper.idleMainLooper();

        LinearLayout header = (LinearLayout) field(activity, "mEpisodeHeader");
        assertTrue("the server's synopsis replaces the plain no-description line",
                textsOf(header).contains("Signal reaches the harbour."));
        assertFalse(hasText(header, "No description for this episode in the catalogue."));
    }

    @Test
    public void theServerSynopsisLeavesACatalogueDescriptionPresent() throws Exception {
        mBackendServer = new LocalServer(path -> {
            if (path.startsWith("/v1/films/episodes/")) {
                return episodeAnswer(1, 1, "Episode 1: Arrival", "A shorter server synopsis.", "null", "", "[]");
            }

            return "{\"enabled\":false,\"items\":[]}";
        });
        UtubotSettings settings = UtubotSettings.instance(RuntimeEnvironment.getApplication());
        settings.setUrl(mBackendServer.url());
        settings.setToken("test");
        FilmDetailsActivity activity = openSeries();

        awaitEpisodeDetails(activity);
        ShadowLooper.idleMainLooper();

        LinearLayout header = (LinearLayout) field(activity, "mEpisodeHeader");
        assertTrue("the catalogue's own description stays",
                hasText(header, "The harbour wakes before the ships do."));
        assertFalse("the server's shorter synopsis does not replace it",
                hasText(header, "A shorter server synopsis."));
    }

    @Test
    public void selectedCardPlaysTheCurrentEpisodeWithoutMoreStreamOrTitleRequests() throws Exception {
        progress(1, 1, 30_000, 60_000, 100);
        mAddonServer = new LocalServer(path -> STREAMS);
        mBackendServer = new LocalServer(path -> path.startsWith("/v1/films/episode-title")
                ? "{\"name\":\"Server episode\"}" : "{}");
        FilmDetailsActivity activity = openSeries();
        UtubotSettings settings = UtubotSettings.instance(RuntimeEnvironment.getApplication());
        settings.setUrl(mBackendServer.url());
        settings.setToken("test");
        awaitPlayEnabled(activity);
        int streamRequests = mAddonServer.count("/stream/");
        clearVideo();

        cardOf((LinearLayout) field(activity, "mEpisodeSlot"), "E1").performClick();
        awaitVideo();

        assertEquals(streamRequests, mAddonServer.count("/stream/"));
        assertEquals(0, mBackendServer.count("/v1/films/episode-title"));
        com.liskovsoft.smartyoutubetv2.common.app.models.data.Video video =
                PlaybackPresenter.instance(RuntimeEnvironment.getApplication()).getVideo();
        assertEquals(1, video.film.season);
        assertEquals(1, video.film.episode);
        assertEquals(30_000L, video.film.startMs);
        assertTrue(video.film.episodeTitle().contains("Arrival"));
    }

    private static final class LocalServer {
        private interface Handler {
            String handle(String path);
        }

        private final ServerSocket mSocket;
        private final Handler mHandler;
        private final int mStatus;
        private final List<String> mPaths = new CopyOnWriteArrayList<>();
        private volatile boolean mStopped;

        private LocalServer(Handler handler) throws IOException {
            this(handler, 200);
        }

        private LocalServer(Handler handler, int status) throws IOException {
            mHandler = handler;
            mStatus = status;
            mSocket = new ServerSocket(0, 0, InetAddress.getByName("127.0.0.1"));
            Thread thread = new Thread(this::accept, "film-details-test-http");
            thread.setDaemon(true);
            thread.start();
        }

        private String url() {
            return "http://127.0.0.1:" + mSocket.getLocalPort();
        }

        private int count(String prefix) {
            int count = 0;

            for (String path : mPaths) {
                if (path.startsWith(prefix)) {
                    count++;
                }
            }

            return count;
        }

        private void close() {
            mStopped = true;

            try {
                mSocket.close();
            } catch (IOException ignored) {
            }
        }

        private void accept() {
            while (!mStopped) {
                try {
                    Socket socket = mSocket.accept();
                    Thread worker = new Thread(() -> serve(socket), "film-details-test-http-worker");
                    worker.setDaemon(true);
                    worker.start();
                } catch (IOException e) {
                    return;
                }
            }
        }

        private void serve(Socket socket) {
            try (Socket s = socket) {
                BufferedReader in = new BufferedReader(new InputStreamReader(s.getInputStream(), StandardCharsets.UTF_8));
                String request = in.readLine();

                if (request == null) {
                    return;
                }

                String path = request.split(" ")[1];
                mPaths.add(path);
                byte[] body = mHandler.handle(path).getBytes(StandardCharsets.UTF_8);
                OutputStream out = s.getOutputStream();
                String reason = mStatus == 200 ? "OK" : "Error";
                String head = "HTTP/1.1 " + mStatus + " " + reason + "\r\nContent-Type: application/json\r\nContent-Length: " + body.length
                        + "\r\nConnection: close\r\n\r\n";
                out.write(head.getBytes(StandardCharsets.UTF_8));
                out.write(body);
                out.flush();
            } catch (IOException ignored) {
            }
        }
    }
}