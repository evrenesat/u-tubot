package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmRatings.Score;

import org.json.JSONObject;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import java.io.IOException;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicReference;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;
import static org.junit.Assert.fail;

/**
 * The scores of a title on this TV: what the server states (IMDb out of ten, Rotten Tomatoes in percent), the
 * badge a poster carries, the store that keeps what was learned, and the one ask that fills it.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotFilmRatingsTest {
    private static final long NOW = 1_800_000_000_000L;
    /** The width bound of a poster badge, as the branch measured it (14 characters at 14sp inside the 108dp poster) */
    private static final int POSTER_BADGE_MAX_CHARS = 14;
    private Context mContext;

    @Before
    public void setUp() {
        mContext = RuntimeEnvironment.application;
        mContext.getSharedPreferences("utubot_films_ratings", Context.MODE_PRIVATE).edit().clear().commit();
    }

    private static Video poster(String id) {
        Video video = new Video();
        video.filmCard = new UtubotFilmCard("movie", id, "Title " + id, "http://p/" + id + ".jpg");

        return video;
    }

    /** The server as a fake source: the scores it answers with, and the ids it was asked for */
    private static final class FakeSource implements UtubotFilmRatings.Source {
        final Map<String, Score> answers = new LinkedHashMap<>();
        final List<List<String>> asked = new ArrayList<>();
        boolean down;

        @Override
        public Map<String, Score> ratings(List<String> ids) throws IOException {
            asked.add(new ArrayList<>(ids));

            if (down) {
                throw new IOException("The backend could not be reached");
            }

            Map<String, Score> result = new LinkedHashMap<>();

            for (String id : ids) {
                result.put(id, answers.getOrDefault(id, new Score(0, 0, 0, NOW)));
            }

            return result;
        }
    }

    @Test
    public void theBadgeOfAPosterIsTheImdbAndTheRottenTomatoesScore() {
        assertEquals("IMDb 8.9 · 91%", new Score(8.9, 91, 0, NOW).badge());
        assertEquals("91%", new Score(0, 91, 87, NOW).badge());
        assertEquals("IMDb 8.9", new Score(8.9, 0, 0, NOW).badge());
        assertEquals("", new Score(0, 0, 0, NOW).badge());
    }

    @Test
    public void theBadgeOfTheHighestOrdinaryScoreFitsThePoster() {
        assertEquals("IMDb 9.9 · 99%", new Score(9.9, 99, 87, NOW).badge());
        assertTrue("the badge of the highest ordinary score fits a poster",
                new Score(9.9, 99, 87, NOW).badge().length() <= POSTER_BADGE_MAX_CHARS);
    }

    @Test
    public void theDetailsScreenNamesTheCriticsAndTheAudienceScoreApart() {
        Score score = new Score(8.9, 91, 87, NOW);

        assertEquals("IMDb 8.9", score.imdbText());
        assertEquals("RT 91%", score.criticsText());
        assertEquals("audience 87%", score.audienceText());
        assertFalse(score.isEmpty());
        assertTrue(new Score(0, 0, 0, NOW).isEmpty());
    }

    @Test
    public void theServersWordsAreReadAndWhatIsOutOfRangeIsNot() throws Exception {
        Score found = UtubotFilmRatings.parse(new JSONObject(
                "{\"id\":\"tt1\",\"imdb\":8.9,\"rt_critics\":91,\"rt_audience\":87}"), NOW);

        assertEquals(8.9, found.imdb, 0.0001);
        assertEquals(91, found.critics);
        assertEquals(87, found.audience);
        assertEquals(NOW, found.at);
        assertEquals(0, UtubotFilmRatings.parse(new JSONObject("{\"imdb\":42,\"rt_critics\":191}"), NOW).imdb, 0.0001);
        assertEquals(0, UtubotFilmRatings.parse(new JSONObject("{\"imdb\":-1}"), NOW).critics);
        assertTrue(UtubotFilmRatings.parse(null, NOW).isEmpty());
    }

    @Test
    public void whatThisTvWasToldIsKeptAndReadBack() {
        Map<String, Score> scores = new LinkedHashMap<>();
        scores.put("tt1", new Score(8.9, 91, 87, NOW));
        scores.put("tt2", new Score(0, 0, 0, NOW));

        UtubotFilmRatings.save(mContext, scores);
        Map<String, Score> read = UtubotFilmRatings.load(mContext);

        assertEquals(2, read.size());
        assertEquals(8.9, read.get("tt1").imdb, 0.0001);
        assertEquals(91, read.get("tt1").critics);
        assertEquals(87, read.get("tt1").audience);
        assertTrue(read.get("tt2").isEmpty());
    }

    @Test
    public void anUnreadableStoreIsAnEmptyOne() {
        mContext.getSharedPreferences("utubot_films_ratings", Context.MODE_PRIVATE).edit()
                .putString("scores", "not a store").commit();

        assertTrue(UtubotFilmRatings.load(mContext).isEmpty());
    }

    @Test
    public void oneAskFillsTheTitlesTheTvDoesNotKnowYet() throws IOException {
        FakeSource source = new FakeSource();
        source.answers.put("tt1", new Score(8.9, 91, 87, NOW));

        Map<String, Score> first = UtubotFilmRatings.refresh(mContext, source, Arrays.asList("tt1", "tt2", "tt1"));

        assertEquals(Collections.singletonList(Arrays.asList("tt1", "tt2")), source.asked);
        assertEquals(8.9, first.get("tt1").imdb, 0.0001);
        assertEquals("IMDb 8.9 · 91%", UtubotFilmRatings.load(mContext).get("tt1").badge());
        assertTrue("a title the server knows nothing about is kept as asked", first.get("tt2").isEmpty());
    }

    @Test
    public void aTitleTheTvAlreadyHasIsNotAskedAgain() throws IOException {
        FakeSource source = new FakeSource();
        source.answers.put("tt1", new Score(8.9, 91, 0, NOW));
        UtubotFilmRatings.refresh(mContext, source, Collections.singletonList("tt1"));

        UtubotFilmRatings.refresh(mContext, source, Collections.singletonList("tt1"));

        assertEquals(1, source.asked.size());
    }

    @Test
    public void aTitleAskedAboutYesterdayIsAskedAgain() throws IOException {
        FakeSource source = new FakeSource();
        source.answers.put("tt1", new Score(8.9, 91, 0, NOW));
        UtubotFilmRatings.refresh(mContext, source, Collections.singletonList("tt1"));
        long yesterday = System.currentTimeMillis() - UtubotFilmRatings.STALE_MS - 1;
        mContext.getSharedPreferences("utubot_films_ratings", Context.MODE_PRIVATE).edit()
                .putString("scores", "[{\"id\":\"tt1\",\"imdb\":8.9,\"critics\":91,\"audience\":0,\"at\":"
                        + yesterday + "}]").commit();

        UtubotFilmRatings.refresh(mContext, source, Collections.singletonList("tt1"));

        assertEquals(2, source.asked.size());
    }

    @Test
    public void aServerThatCannotBeReachedLeavesWhatTheTvKnows() {
        FakeSource source = new FakeSource();
        source.down = true;

        try {
            UtubotFilmRatings.refresh(mContext, source, Collections.singletonList("tt1"));
            fail("the ask of an unreachable server is a failure the caller sees");
        } catch (IOException expected) {
            assertTrue(UtubotFilmRatings.load(mContext).isEmpty());
        }
    }

    @Test
    public void aTitleNotShownForADayIsDroppedFromTheStore() throws IOException {
        FakeSource source = new FakeSource();
        source.answers.put("tt_new", new Score(8.0, 80, 0, NOW));
        long yesterday = System.currentTimeMillis() - UtubotFilmRatings.STALE_MS - 60_000;
        mContext.getSharedPreferences("utubot_films_ratings", Context.MODE_PRIVATE).edit()
                .putString("scores", "[{\"id\":\"tt_old\",\"imdb\":7.0,\"critics\":70,\"audience\":0,\"at\":"
                        + yesterday + "}]").commit();

        UtubotFilmRatings.refresh(mContext, source, Collections.singletonList("tt_new"));

        Map<String, Score> store = UtubotFilmRatings.load(mContext);
        assertTrue(store.containsKey("tt_new"));
        assertFalse("the entry of a title older than a day is dropped when the store is written",
                store.containsKey("tt_old"));
    }

    @Test
    public void twoScreensRefreshingAtOnceKeepBothScores() throws Exception {
        AtomicReference<IOException> failure = new AtomicReference<>();
        UtubotFilmRatings.Source slow = ids -> {
            try {
                Thread.sleep(120);
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
            }

            Map<String, Score> result = new LinkedHashMap<>();

            for (String id : ids) {
                result.put(id, new Score(8.0, 80, 0, System.currentTimeMillis()));
            }

            return result;
        };
        Thread browse = new Thread(() -> {
            try {
                UtubotFilmRatings.refresh(mContext, slow, Collections.singletonList("tt_browse"));
            } catch (IOException e) {
                failure.set(e);
            }
        });
        Thread details = new Thread(() -> {
            try {
                UtubotFilmRatings.refresh(mContext, slow, Collections.singletonList("tt_details"));
            } catch (IOException e) {
                failure.set(e);
            }
        });

        browse.start();
        Thread.sleep(20);
        details.start();
        browse.join(10_000);
        details.join(10_000);

        assertNull(failure.get());
        Map<String, Score> store = UtubotFilmRatings.load(mContext);
        assertTrue(store.containsKey("tt_browse"));
        assertTrue("the second screen's scores survive the first screen's write", store.containsKey("tt_details"));
    }

    @Test
    public void aTitleTheServerHasNoScoreOfIsNotAskedAgainBeforeADay() throws IOException {
        FakeSource source = new FakeSource();

        UtubotFilmRatings.refresh(mContext, source, Collections.singletonList("tt1"));
        UtubotFilmRatings.refresh(mContext, source, Collections.singletonList("tt1"));

        assertEquals("the answer with no score is kept like any other, so the title is not asked again", 1, source.asked.size());
        assertTrue(UtubotFilmRatings.load(mContext).get("tt1").isEmpty());
    }

    @Test
    public void aScreenWaitingOnItsServerDoesNotHoldUpAnotherScreensStore() throws Exception {
        CountDownLatch asking = new CountDownLatch(1);
        CountDownLatch release = new CountDownLatch(1);
        CountDownLatch quickDone = new CountDownLatch(1);
        AtomicReference<IOException> failure = new AtomicReference<>();
        AtomicReference<Map<String, Score>> second = new AtomicReference<>();
        UtubotFilmRatings.Source slow = ids -> {
            asking.countDown();

            try {
                release.await(5, TimeUnit.SECONDS);
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
            }

            Map<String, Score> result = new LinkedHashMap<>();
            result.put("tt_slow", new Score(8.0, 80, 0, System.currentTimeMillis()));

            return result;
        };
        FakeSource fast = new FakeSource();
        fast.answers.put("tt_fast", new Score(7.0, 70, 0, NOW));
        Thread waiting = new Thread(() -> {
            try {
                UtubotFilmRatings.refresh(mContext, slow, Collections.singletonList("tt_slow"));
            } catch (IOException e) {
                failure.set(e);
            }
        });
        Thread quick = new Thread(() -> {
            try {
                second.set(UtubotFilmRatings.refresh(mContext, fast, Collections.singletonList("tt_fast")));
            } catch (IOException e) {
                failure.set(e);
            } finally {
                quickDone.countDown();
            }
        });

        waiting.start();
        assertTrue("the first screen reached its server and is waiting on it", asking.await(5, TimeUnit.SECONDS));
        quick.start();
        assertTrue("the store is free while a screen waits on its server", quickDone.await(5, TimeUnit.SECONDS));
        assertTrue("the screen that waits is still waiting", waiting.isAlive());
        release.countDown();
        waiting.join(5_000);
        quick.join(5_000);

        assertNull(failure.get());
        assertTrue(second.get().containsKey("tt_fast"));
        assertTrue("the scores of the screen that waited are kept beside the other's",
                UtubotFilmRatings.load(mContext).containsKey("tt_slow"));
    }

    @Test
    public void onlyAChangedScoreIsWorthDrawingTheRowsAgain() {
        Map<String, Score> before = new LinkedHashMap<>();
        before.put("tt1", new Score(8.9, 91, 0, NOW));
        before.put("tt2", new Score(0, 0, 0, NOW));

        Map<String, Score> later = new LinkedHashMap<>(before);
        later.put("tt1", new Score(8.9, 91, 0, NOW + 1000));
        assertTrue(UtubotFilmRatings.same(before, later));

        later.put("tt2", new Score(7.4, 0, 0, NOW));
        assertFalse(UtubotFilmRatings.same(before, later));
        assertFalse("a store that went away is not the same scores", UtubotFilmRatings.same(before, null));
        assertTrue(UtubotFilmRatings.same(null, null));
    }

    @Test
    public void theTitlesOfThePostersOnScreenAreAskedInOrder() {
        List<String> ids = UtubotFilmRatings.idsOf(Arrays.asList(poster("tt1"), poster("tt2"), poster("tt1"), null));

        assertEquals(Arrays.asList("tt1", "tt2"), ids);
        assertTrue(UtubotFilmRatings.idsOf(null).isEmpty());
    }

    @Test
    public void aPosterCarriesTheBadgeOfTheScoreThisTvKnows() {
        Video withScore = UtubotFilmsBrowse.card("movie", "tt1", "One", "http://p/tt1.jpg", "Film", 0f,
                new Score(8.9, 91, 0, NOW));
        Video withoutScore = UtubotFilmsBrowse.card("movie", "tt2", "Two", "http://p/tt2.jpg", "Film", 0f);
        Video nothingKnown = UtubotFilmsBrowse.card("movie", "tt3", "Three", "http://p/tt3.jpg", "Film", 0f,
                new Score(0, 0, 0, NOW));

        assertEquals("IMDb 8.9 · 91%", withScore.badge);
        assertNull(withoutScore.badge);
        assertNull(nothingKnown.badge);
        assertEquals("Film", withScore.secondTitle);
    }
}