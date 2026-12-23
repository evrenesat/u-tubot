package com.liskovsoft.smartyoutubetv2.common.utubot;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsProgress.Entry;

import org.json.JSONArray;
import org.json.JSONObject;
import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import java.io.IOException;
import java.util.Collections;
import java.util.concurrent.atomic.AtomicReference;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;
import static org.junit.Assert.fail;

/** The progress endpoints through the backend client: request shapes, the feed, the 400 refusal and the auth header. */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotProgressClientTest {
    private static final String TOKEN = "secret-token";
    private static final String FILM = "tt0120737";
    private TinyHttpServer mServer;
    private final AtomicReference<String> mMethod = new AtomicReference<>();
    private final AtomicReference<String> mPath = new AtomicReference<>();
    private final AtomicReference<String> mQuery = new AtomicReference<>();
    private final AtomicReference<String> mBody = new AtomicReference<>();
    private final AtomicReference<String> mAuth = new AtomicReference<>();
    private final AtomicReference<String> mPrefsBody = new AtomicReference<>();
    private volatile int mPutCode = 200;
    private volatile int mDeleteCode = 200;

    @Before
    public void start() throws IOException {
        mServer = new TinyHttpServer();
        mServer.on("/v1/films/prefs/progress", request -> {
            mPath.set(request.path);
            mPrefsBody.set(request.body);

            return new TinyHttpServer.Response(200, "{\"progress_conflict\":\"furthest\"}");
        });
        mServer.on("/v1/films/progress", request -> {
            mMethod.set(request.method);
            mPath.set(request.path);
            mQuery.set(request.query);
            mBody.set(request.body);
            mAuth.set(request.headers.get("authorization"));

            if ("DELETE".equals(request.method) && mDeleteCode != 200) {
                return new TinyHttpServer.Response(mDeleteCode, "{\"error\":\"bad id\"}");
            }

            if ("PUT".equals(request.method) && mPutCode != 200) {
                return new TinyHttpServer.Response(mPutCode, "{\"error\":\"bad item " + FILM + "\"}");
            }

            if ("POST".equals(request.method) && request.path.endsWith("/resolve")) {
                return new TinyHttpServer.Response(200, "{\"ok\":true,\"seq\":9,\"item\":{\"id\":\"" + FILM + "\",\"title_id\":\"" + FILM
                        + "\",\"type\":\"movie\",\"name\":\"Heat\",\"poster\":\"\",\"season\":0,\"episode\":0,\"position_ms\":900000,"
                        + "\"duration_ms\":6000000,\"updated_ms\":800,\"device\":\"resolved\",\"watched\":false,\"removed\":false,\"seq\":9}}");
            }

            if ("GET".equals(request.method)) {
                return new TinyHttpServer.Response(200, "{\"seq\":7,\"more\":false,\"items\":[{\"id\":\"" + FILM + "\",\"title_id\":\"" + FILM
                        + "\",\"type\":\"movie\",\"name\":\"Heat\",\"poster\":\"\",\"season\":0,\"episode\":0,\"position_ms\":600000,"
                        + "\"duration_ms\":6000000,\"updated_ms\":500,\"device\":\"Den\",\"watched\":false,\"removed\":false,\"seq\":7}]}");
            }

            return new TinyHttpServer.Response(200, "{\"stored\":1,\"ignored\":0,\"seq\":8}");
        });
    }

    @After
    public void stop() {
        mServer.stop();
    }

    private String base() {
        return "http://127.0.0.1:" + mServer.getPort() + "/";
    }

    private static Entry entry(String id, long position, long updated, boolean removed) {
        return new Entry(id, "movie", id, "Heat", "https://p/x.jpg", 0, 0, position, 6_000_000L, updated, "Den", removed, 0);
    }

    @Test
    public void putSendsTheItemsInTheContractShapeWithTheToken() throws Exception {
        UtubotClient client = new UtubotClient(base(), TOKEN);
        client.putProgress(Collections.singletonList(entry(FILM, 600_000, 500, false)));

        assertEquals("PUT", mMethod.get());
        assertEquals("/v1/films/progress", mPath.get());
        assertEquals("Bearer " + TOKEN, mAuth.get());
        JSONObject item = new JSONObject(mBody.get()).getJSONArray("items").getJSONObject(0);
        assertEquals(FILM, item.getString("id"));
        assertEquals(FILM, item.getString("title_id"));
        assertEquals("movie", item.getString("type"));
        assertEquals(600_000, item.getLong("position_ms"));
        assertEquals(6_000_000, item.getLong("duration_ms"));
        assertEquals(500, item.getLong("updated_ms"));
        assertEquals("Den", item.getString("device"));
        assertFalse("a film has no season", item.has("season"));
    }

    @Test
    public void anEpisodeCarriesItsSeasonAndEpisode() throws Exception {
        Entry episode = new Entry("tt0903747:3:7", "series", "tt0903747", "Show", "", 3, 7, 60_000, 2_700_000, 9, "Den", false, 0);
        new UtubotClient(base(), TOKEN).putProgress(Collections.singletonList(episode));

        JSONObject item = new JSONObject(mBody.get()).getJSONArray("items").getJSONObject(0);
        assertEquals("tt0903747:3:7", item.getString("id"));
        assertEquals("series", item.getString("type"));
        assertEquals(3, item.getInt("season"));
        assertEquals(7, item.getInt("episode"));
    }

    @Test
    public void aPutOfAPositionOfZeroKeepsTheZeroAndNoRemovalFlag() throws Exception {
        new UtubotClient(base(), TOKEN).putProgress(Collections.singletonList(entry(FILM, 0, 900, false)));

        JSONObject item = new JSONObject(mBody.get()).getJSONArray("items").getJSONObject(0);
        assertEquals(0, item.getLong("position_ms"));
        assertFalse("removals are sent with DELETE, never as a PUT item", item.has("removed"));
    }

    @Test
    public void aBadItemIsARefusalNamingTheId() throws Exception {
        mPutCode = 400;

        try {
            new UtubotFilmProgressSource(new UtubotClient(base(), TOKEN)).put(Collections.singletonList(entry(FILM, 1, 1, false)));
            fail("a 400 is refused for good");
        } catch (UtubotFilmProgressSync.Refused expected) {
            assertTrue(expected.getMessage().contains("HTTP 400"));
        }
    }

    @Test
    public void aServerErrorStaysAPlainFailureSoTheBatchStaysQueued() throws Exception {
        mPutCode = 500;

        try {
            new UtubotFilmProgressSource(new UtubotClient(base(), TOKEN)).put(Collections.singletonList(entry(FILM, 1, 1, false)));
            fail("a 500 is a failure");
        } catch (UtubotFilmProgressSync.Refused unexpected) {
            fail("a 500 must not be a refusal");
        } catch (IOException expected) {
            assertTrue(expected.getMessage().contains("HTTP 500"));
        }
    }

    @Test
    public void feedIsReadWithItsSeqMoreFlagAndRemovals() throws Exception {
        UtubotFilmProgressSync.Feed feed = new UtubotClient(base(), TOKEN).progress(3);

        assertEquals("GET", mMethod.get());
        assertEquals("since=3", mQuery.get());
        assertEquals(7, feed.seq);
        assertFalse(feed.more);
        assertEquals(1, feed.items.size());
        assertEquals("Den", feed.items.get(0).device);
        assertEquals(600_000, feed.items.get(0).positionMs);
        assertEquals(500, feed.items.get(0).updatedAt);
        assertEquals(7, feed.items.get(0).seq);
    }

    @Test
    public void deleteCallsTheIdRoute() throws Exception {
        new UtubotClient(base(), TOKEN).deleteProgress(FILM);

        assertEquals("DELETE", mMethod.get());
        assertEquals("/v1/films/progress/" + FILM, mPath.get());
        assertEquals("Bearer " + TOKEN, mAuth.get());
    }

    @Test
    public void resolveReadsTheStoredRowFromTheItemOfTheServersReply() throws Exception {
        Entry stored = new UtubotClient(base(), TOKEN).resolveProgressConflict(FILM, "furthest");

        assertEquals("POST", mMethod.get());
        assertEquals("/v1/films/progress/conflicts/" + FILM + "/resolve", mPath.get());
        assertEquals("{\"choice\":\"furthest\"}", mBody.get());
        assertEquals(FILM, stored.id);
        assertEquals(900_000, stored.positionMs);
        assertEquals(800, stored.updatedAt);
        assertEquals(9, stored.seq);
    }

    @Test
    public void theRuleIsReadAndSavedOnTheAccountsPrefsRoute() throws Exception {
        UtubotClient client = new UtubotClient(base(), TOKEN);

        assertEquals("furthest", client.setProgressConflictMode("furthest"));
        assertTrue(mPrefsBody.get().contains("\"progress_conflict\":\"furthest\""));
        assertEquals("/v1/films/prefs/progress", mPath.get());
    }

    @Test
    public void theRuleIsReadFromThePrefsRouteToo() throws Exception {
        assertEquals("furthest", new UtubotClient(base(), TOKEN).progressConflictMode());
        assertEquals("/v1/films/prefs/progress", mPath.get());
    }

    @Test
    public void aDeleteRefusedWith400IsARefusal() throws Exception {
        mDeleteCode = 400;

        try {
            new UtubotFilmProgressSource(new UtubotClient(base(), TOKEN)).delete("nope");
            fail("a 400 is refused for good");
        } catch (UtubotFilmProgressSync.Refused expected) {
            assertTrue(expected.getMessage().contains("HTTP 400"));
        }
    }
}
