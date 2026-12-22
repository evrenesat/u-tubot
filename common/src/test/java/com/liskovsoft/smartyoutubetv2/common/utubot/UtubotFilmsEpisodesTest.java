package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsCatalog.Episode;

import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertTrue;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotFilmsEpisodesTest {
    private static final long MINUTE = 60_000;
    private static final long NOW = 1_000_000_000L;
    private UtubotFilmsProgress mProgress;

    @Before
    public void setUp() {
        Context context = RuntimeEnvironment.application;
        context.getSharedPreferences("utubot_films_progress", Context.MODE_PRIVATE).edit().clear().commit();
        context.getSharedPreferences("utubot_films_episodes", Context.MODE_PRIVATE).edit().clear().commit();
        context.getSharedPreferences("utubot_films_episode_times", Context.MODE_PRIVATE).edit().clear().commit();
        context.getSharedPreferences("utubot_films_episode_requests", Context.MODE_PRIVATE).edit().clear().commit();
        mProgress = new UtubotFilmsProgress(context);
        mProgress.save("tt9:1:1", "series", "tt9", "Show", "", 1, 1, 44 * MINUTE, 45 * MINUTE, 1);
    }

    private static List<Episode> episodes() {
        return Arrays.asList(new Episode(1, 1, "A"), new Episode(1, 2, "B"));
    }

    @Test
    public void aMissingListIsFetchedAndTheRowGetsItsNextCard() {
        List<String> asked = new ArrayList<>();

        int stored = UtubotFilmsEpisodes.refresh(mProgress, titleId -> {
            asked.add(titleId);
            return episodes();
        }, NOW);

        assertEquals(Collections.singletonList("tt9"), asked);
        assertEquals(1, stored);
        assertEquals("Next: S01E02 B", mProgress.continueRow(NOW).get(0).subtitle());
    }

    @Test
    public void aFailedFetchIsLoggedAndRetriedOnlyAfterTheRateLimit() {
        List<String> asked = new ArrayList<>();
        UtubotFilmsEpisodes.Fetch failing = titleId -> {
            asked.add(titleId);
            throw new java.io.IOException("The catalogue is down");
        };

        assertEquals(0, UtubotFilmsEpisodes.refresh(mProgress, failing, NOW));
        assertEquals(0, UtubotFilmsEpisodes.refresh(mProgress, failing, NOW + MINUTE));
        assertEquals(1, asked.size());

        UtubotFilmsEpisodes.refresh(mProgress, titleId -> {
            asked.add(titleId);
            return episodes();
        }, NOW + UtubotFilmsProgress.EPISODE_REQUEST_GAP_MS);

        assertEquals(2, asked.size());
        assertTrue(mProgress.episodesStoredAt("tt9") > 0);
    }

    @Test
    public void aStaleListIsFetchedAgainOnceTheRateLimitAllows() {
        mProgress.rememberEpisodes("tt9", episodes(), NOW);
        long later = NOW + UtubotFilmsProgress.EPISODES_FRESH_MS;
        List<String> asked = new ArrayList<>();

        UtubotFilmsEpisodes.refresh(mProgress, titleId -> {
            asked.add(titleId);
            return Arrays.asList(new Episode(1, 1, "A"), new Episode(1, 2, "B"), new Episode(1, 3, "C"));
        }, later);

        assertEquals(Collections.singletonList("tt9"), asked);
        assertEquals(later, mProgress.episodesStoredAt("tt9"));
        assertEquals("Next: S01E02 B", mProgress.continueRow(later).get(0).subtitle());
    }

    @Test
    public void aFreshListIsNotFetched() {
        mProgress.rememberEpisodes("tt9", episodes(), NOW);
        List<String> asked = new ArrayList<>();

        assertEquals(0, UtubotFilmsEpisodes.refresh(mProgress, titleId -> {
            asked.add(titleId);
            return episodes();
        }, NOW + MINUTE));
        assertTrue(asked.isEmpty());
    }

    @Test
    public void theListIsStoredAsAPlainArrayWithItsTimeInItsOwnPrefs() throws Exception {
        mProgress.rememberEpisodes("tt9", episodes(), NOW);

        String stored = RuntimeEnvironment.application.getSharedPreferences("utubot_films_episodes", Context.MODE_PRIVATE).getString("tt9", null);

        assertTrue(stored.startsWith("["));
        assertEquals(NOW, RuntimeEnvironment.application.getSharedPreferences("utubot_films_episode_times", Context.MODE_PRIVATE)
                .getLong("tt9", 0));
        assertEquals(NOW, mProgress.episodesStoredAt("tt9"));
    }

    @Test
    public void theKeptListCarriesNoEpisodeDetails() throws Exception {
        // nothing reads the details back and the list is never pruned, so they are not kept (UTB-1299)
        mProgress.rememberEpisodes("tt9", Arrays.asList(
                new Episode(1, 1, "A", 0, "A synopsis", "", 45, "https://images.example.com/a.jpg")), NOW);

        String stored = RuntimeEnvironment.application.getSharedPreferences("utubot_films_episodes", Context.MODE_PRIVATE).getString("tt9", null);
        org.json.JSONArray list = new org.json.JSONArray(stored);
        org.json.JSONArray first = list.getJSONArray(0);

        assertEquals(4, first.length());
        assertEquals(1, first.getInt(0));
        assertEquals(1, first.getInt(1));
        assertEquals("A", first.optString(2));
        assertEquals(0, first.optLong(3));
    }

    @Test
    public void aKeptListWithDetailsFromAnEarlierBuildStillReads() {
        String withDetails = new org.json.JSONArray()
                .put(new org.json.JSONArray().put(1).put(1).put("A").put(0).put("A synopsis").put(45).put("https://images.example.com/a.jpg"))
                .put(new org.json.JSONArray().put(1).put(2).put("B").put(0)).toString();
        RuntimeEnvironment.application.getSharedPreferences("utubot_films_episodes", Context.MODE_PRIVATE)
                .edit().putString("tt9", withDetails).commit();

        assertEquals("Next: S01E02 B", mProgress.continueRow(NOW).get(0).subtitle());
    }

    @Test
    public void anEpisodeListWithoutDetailsStillReads() {
        String plain = new org.json.JSONArray()
                .put(new org.json.JSONArray().put(1).put(1).put("A").put(0))
                .put(new org.json.JSONArray().put(1).put(2).put("B").put(0)).toString();
        RuntimeEnvironment.application.getSharedPreferences("utubot_films_episodes", Context.MODE_PRIVATE)
                .edit().putString("tt9", plain).commit();

        assertEquals(0, mProgress.episodesStoredAt("tt9"));
        assertEquals("Next: S01E02 B", mProgress.continueRow(NOW).get(0).subtitle());
    }

    @Test
    public void theWrappedListOfAnEarlierBuildIsReadAndMigrated() throws Exception {
        String wrapped = new org.json.JSONObject().put("at", NOW).put("episodes", new org.json.JSONArray()
                .put(new org.json.JSONArray().put(1).put(1).put("A").put(0))
                .put(new org.json.JSONArray().put(1).put(2).put("B").put(0))).toString();
        RuntimeEnvironment.application.getSharedPreferences("utubot_films_episodes", Context.MODE_PRIVATE).edit().putString("tt9", wrapped).commit();

        assertEquals(NOW, mProgress.episodesStoredAt("tt9"));
        assertEquals("Next: S01E02 B", mProgress.continueRow(NOW).get(0).subtitle());
    }

    @Test
    public void anInterruptedRequestGivesItsRateLimitBack() {
        List<String> asked = new ArrayList<>();
        UtubotFilmsEpisodes.Fetch interrupted = titleId -> {
            asked.add(titleId);
            throw new java.io.InterruptedIOException("interrupted");
        };

        assertEquals(0, UtubotFilmsEpisodes.refresh(mProgress, interrupted, NOW));
        assertEquals(1, asked.size());
        assertTrue(mProgress.claimEpisodeRequest("tt9", NOW + MINUTE));
    }

    @Test
    public void theFetchIsRateLimitedPerTitle() {
        List<String> asked = new ArrayList<>();
        UtubotFilmsEpisodes.Fetch empty = titleId -> {
            asked.add(titleId);
            return Collections.emptyList();
        };

        UtubotFilmsEpisodes.refresh(mProgress, empty, NOW);
        UtubotFilmsEpisodes.refresh(mProgress, empty, NOW + MINUTE);

        assertEquals(1, asked.size());
    }
}
