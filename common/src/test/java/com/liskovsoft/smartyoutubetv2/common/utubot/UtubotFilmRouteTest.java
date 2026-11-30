package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmReleases.Facts;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.ProcessedItem;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.ProcessedList;

import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import java.util.ArrayList;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

/**
 * A backend id is a YouTube video or a film release (#393): a film id never reaches the YouTube player. A release this TV knows opens as a
 * film, an unknown one with the server's facts is saved and opens as a film, one without facts is said plainly, a YouTube id is left alone.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotFilmRouteTest {
    private static final String FILM_ID = "ff0e374efa8";
    private static final String YOUTUBE_ID = "Lqig_Ui9Hh0";

    private Context mContext;
    private final List<String> mFilms = new ArrayList<>();
    private int mUnknown;

    private final UtubotFilmCutOpen.Router mRouter = new UtubotFilmCutOpen.Router() {
        @Override
        public void film(String videoId, String title) {
            mFilms.add(videoId);
        }

        @Override
        public void filmUnknown() {
            mUnknown++;
        }
    };

    @Before
    public void setUp() {
        mContext = RuntimeEnvironment.application;
        mContext.getSharedPreferences("utubot_film_releases", Context.MODE_PRIVATE).edit().clear().commit();
    }

    private static Facts stated() {
        return Facts.fromBackend(FILM_ID, "tt0338013", "movie", "tt0338013", "Eternal Sunshine", null, 0, 0, "Eternal.Sunshine.mkv", 74_200L);
    }

    @Test
    public void aKnownFilmRelease_opensInTheFilmPlayer() {
        new UtubotFilmReleases(mContext).remember(stated(), 1);

        assertTrue(UtubotFilmCutOpen.route(mContext, FILM_ID, "Eternal Sunshine", null, mRouter));
        assertEquals(1, mFilms.size());
        assertEquals(0, mUnknown);
    }

    @Test
    public void anUnknownFilmWithFactsFromTheServer_isSavedAndOpensInTheFilmPlayer() {
        assertTrue(UtubotFilmCutOpen.route(mContext, FILM_ID, "Eternal Sunshine", stated(), mRouter));

        assertEquals(FILM_ID, mFilms.get(0));
        Facts saved = new UtubotFilmReleases(mContext).find(FILM_ID);
        assertNotNull(saved);
        assertEquals("tt0338013", saved.progressId);
        assertEquals("Eternal.Sunshine.mkv|74200", saved.releaseKey());
    }

    @Test
    public void aFilmIdWithoutFacts_isSaidPlainlyAndNeverOpened() {
        assertTrue(UtubotFilmCutOpen.route(mContext, FILM_ID, "Eternal Sunshine", null, mRouter));

        assertTrue(mFilms.isEmpty());
        assertEquals(1, mUnknown);
        assertNull(new UtubotFilmReleases(mContext).find(FILM_ID));
    }

    @Test
    public void aYouTubeId_isLeftToTheYouTubePlayer() {
        assertFalse(UtubotFilmCutOpen.route(mContext, YOUTUBE_ID, "A talk", null, mRouter));

        assertTrue(mFilms.isEmpty());
        assertEquals(0, mUnknown);
    }

    @Test
    public void theFilmShapeIsLowerCaseHexAfterAnF() {
        assertTrue(UtubotFilmCutOpen.looksLikeFilmId(FILM_ID));
        assertFalse(UtubotFilmCutOpen.looksLikeFilmId(YOUTUBE_ID));
        assertFalse(UtubotFilmCutOpen.looksLikeFilmId("ff0e374efaZ"));
        assertFalse(UtubotFilmCutOpen.looksLikeFilmId("ff0e374efa"));
        assertFalse(UtubotFilmCutOpen.looksLikeFilmId(null));
    }

    @Test
    public void theProcessedAnswerCarriesTheFilmFacts() throws Exception {
        String body = "{\"videos\":[{\"video_id\":\"" + FILM_ID + "\",\"title\":\"Severance  S2 E5\",\"film\":{\"progress_id\":\"tt1:2:5\","
                + "\"type\":\"series\",\"title_id\":\"tt1\",\"name\":\"Severance\",\"season\":2,\"episode\":5,"
                + "\"file_name\":\"Sev.mkv\",\"stream_size\":1500,\"poster\":\"https://p/x.jpg\"}},"
                + "{\"video_id\":\"" + YOUTUBE_ID + "\",\"title\":\"A talk\"}]}";
        ProcessedList list = UtubotParser.parseProcessed(body);
        ProcessedItem film = list.videos.get(0);

        assertEquals("tt1:2:5", film.film.progressId);
        assertEquals(2, film.film.season);
        assertEquals("Sev.mkv|1500", film.film.releaseKey());
        assertNull(list.videos.get(1).film);
    }

    @Test
    public void theFactsSurviveTheBrowseCacheAndACardCopy() throws Exception {
        Facts again = Facts.fromJson(stated().toJson());

        assertEquals(FILM_ID, again.videoId);
        assertEquals("Eternal.Sunshine.mkv|74200", again.releaseKey());
        assertEquals("tt0338013", again.titleId);

        com.liskovsoft.smartyoutubetv2.common.app.models.data.Video card = new com.liskovsoft.smartyoutubetv2.common.app.models.data.Video();
        card.videoId = FILM_ID;
        card.releaseFacts = stated();

        assertNotNull(com.liskovsoft.smartyoutubetv2.common.app.models.data.Video.from(card).releaseFacts);
        assertNull(Facts.fromJson(new org.json.JSONObject()));
    }

    @Test
    public void aFilmIdWithoutLocalFacts_isLookedUpInTheServersProcessedList() {
        ProcessedItem withFacts = new ProcessedItem();
        withFacts.videoId = FILM_ID;
        withFacts.film = stated();
        ProcessedItem youtube = new ProcessedItem();
        youtube.videoId = YOUTUBE_ID;
        ProcessedList list = new ProcessedList();
        list.videos = java.util.Arrays.asList(youtube, withFacts);

        assertEquals("tt0338013", UtubotFilmCutOpen.factsIn(list, FILM_ID).progressId);
        assertNull(UtubotFilmCutOpen.factsIn(list, YOUTUBE_ID));
        assertNull(UtubotFilmCutOpen.factsIn(list, "f000000000a"));
        assertNull(UtubotFilmCutOpen.factsIn(null, FILM_ID));
    }
}
