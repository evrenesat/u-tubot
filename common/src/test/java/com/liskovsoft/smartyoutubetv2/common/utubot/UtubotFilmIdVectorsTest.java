package com.liskovsoft.smartyoutubetv2.common.utubot;

import org.json.JSONArray;
import org.json.JSONObject;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import java.io.File;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertTrue;

/**
 * The film id is the same on the TV and the backend: both read {@code ai/film_id_vectors.json}
 * ({@code ai-backend/tests/test_film_id_vectors.py} is the other side).
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotFilmIdVectorsTest {
    private static JSONArray vectors() throws Exception {
        File file = new File("../ai/film_id_vectors.json");

        if (!file.exists()) {
            file = new File("ai/film_id_vectors.json");
        }

        return new JSONObject(new String(Files.readAllBytes(file.toPath()), StandardCharsets.UTF_8)).getJSONArray("vectors");
    }

    @Test
    public void everySharedVectorGivesTheSameKeyAndId() throws Exception {
        JSONArray all = vectors();
        assertTrue(all.length() >= 8);

        for (int i = 0; i < all.length(); i++) {
            JSONObject one = all.getJSONObject(i);
            String name = one.getString("name");

            assertEquals(name, one.getString("normalized"), UtubotFilmPlay.normalizeReleaseKey(one.getString("release_key")));
            assertEquals(name, one.getString("video_id"),
                    UtubotFilmPlay.filmVideoId(one.getString("source_key"), one.getString("release_key")));
        }
    }

    @Test
    public void aStreamNameWithLineBreaksAndSpacesGivesTheKeyTheBackendHashes() {
        UtubotFilmPlay film = new UtubotFilmPlay("tt0338013", "movie", "tt0338013", "Eternal Sunshine", null, 0, 0, "https://h/f.mkv",
                " [RD+] Torrentio\n1080p 💾 1.88 GB ⚙️ ThePirateBay ", 0, 1_883_000_000L);

        assertEquals("[RD+] Torrentio 1080p 💾 1.88 GB ⚙️ ThePirateBay |1883000000", film.releaseKey());
        assertEquals(UtubotFilmPlay.filmVideoId("imdb:tt0338013", film.releaseKey()), film.videoId());
    }
}
