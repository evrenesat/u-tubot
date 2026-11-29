package com.liskovsoft.smartyoutubetv2.common.utubot;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotStremioClient.ImportedItem;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotStremioClient.ImportResult;

import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import java.io.IOException;
import java.util.List;
import java.util.concurrent.atomic.AtomicReference;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;
import static org.junit.Assert.fail;

/**
 * The Stremio library client against a local fake backend (no real network): the connection status,
 * the mapped items and counts, and failure messages that never quote the backend address.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotStremioClientTest {
    private static final String BACKEND = "https://backend.example.com";
    private TinyHttpServer mServer;
    private final AtomicReference<String> mMethod = new AtomicReference<>();
    private final AtomicReference<String> mPath = new AtomicReference<>();

    @Before
    public void start() throws IOException {
        mServer = new TinyHttpServer();
    }

    @After
    public void stop() {
        mServer.stop();
    }

    private UtubotStremioClient client() {
        return new UtubotStremioClient("http://127.0.0.1:" + mServer.getPort(), "the-token");
    }

    @Test
    public void statusReflectsTheBackendFlag() throws Exception {
        mServer.on("/v1/films/stremio/status", request -> new TinyHttpServer.Response(200, "{\"set\":true}"));

        assertTrue(client().status());

        mServer.on("/v1/films/stremio/status", request -> new TinyHttpServer.Response(200, "{\"set\":false}"));
        assertFalse(client().status());
    }

    @Test
    public void everyRequestCarriesTheDeviceToken() throws Exception {
        java.util.concurrent.atomic.AtomicReference<String> auth = new java.util.concurrent.atomic.AtomicReference<>();
        mServer.on("/v1/films/library", request -> {
            auth.set(request.headers.get("authorization"));
            return new TinyHttpServer.Response(200, "{\"connected\":false,\"items\":[],\"continue\":[]}");
        });

        client().library();

        assertEquals("Bearer the-token", auth.get());
    }

    @Test
    public void statusUsesAGet() throws Exception {
        mServer.on("/v1/films/stremio/status", request -> {
            mMethod.set(request.method);
            mPath.set(request.path);
            return new TinyHttpServer.Response(200, "{\"set\":true}");
        });

        client().status();

        assertEquals("GET", mMethod.get());
        assertEquals("/v1/films/stremio/status", mPath.get());
    }

    @Test
    public void importReturnsTheItemsAndTheCounts() throws Exception {
        String body = "{\"watchlist\":2,\"resume\":1,\"watched\":1,\"unmapped\":0,\"items\":["
                + "{\"id\":\"tt0944947\",\"type\":\"series\",\"title_id\":\"tt0944947\",\"name\":\"Show\",\"poster\":\"http://p/s.jpg\",\"season\":0,\"episode\":0,\"position_ms\":120000,\"watched\":false,\"last_watched\":1000},"
                + "{\"id\":\"tt0944947:1:1\",\"type\":\"series\",\"title_id\":\"tt0944947\",\"name\":\"Show\",\"poster\":\"http://p/s.jpg\",\"season\":1,\"episode\":1,\"position_ms\":0,\"watched\":true,\"last_watched\":1001},"
                + "{\"id\":\"tt0111161\",\"type\":\"movie\",\"title_id\":\"tt0111161\",\"name\":\"Film\",\"poster\":\"http://p/m.jpg\",\"season\":0,\"episode\":0,\"position_ms\":0,\"watched\":false,\"last_watched\":0}]}";

        mServer.on("/v1/films/stremio/import", request -> {
            mMethod.set(request.method);
            return new TinyHttpServer.Response(200, body);
        });

        ImportResult result = client().importLibrary();

        assertEquals("POST", mMethod.get());
        assertEquals(3, result.items.size());
        assertEquals(2, result.watchlistCount);
        assertEquals(1, result.resumeCount);
        assertEquals(1, result.watchedCount);
        assertEquals(0, result.unmappedCount);

        ImportedItem series = result.items.get(0);

        assertEquals("tt0944947", series.id);
        assertEquals("series", series.type);
        assertEquals("tt0944947", series.titleId);
        assertEquals(120000L, series.positionMs);
        assertFalse(series.watched);
        assertTrue(series.isTitleLevel());
    }

    @Test
    public void libraryReadsTheKeptLibraryAndStremiosContinueWatchingList() throws Exception {
        String body = "{\"connected\":true,\"synced_at\":1.0,\"watchlist\":1,\"resume\":1,\"watched\":0,\"unmapped\":0,"
                + "\"items\":[{\"id\":\"tt0111161\",\"type\":\"movie\",\"title_id\":\"tt0111161\",\"name\":\"Film\",\"poster\":\"\",\"season\":0,\"episode\":0,\"position_ms\":0,\"watched\":false,\"last_watched\":\"2026-11-20T19:30:00.000Z\",\"last_watched_ms\":1000}],"
                + "\"continue\":[{\"id\":\"tt0944947:1:3\",\"type\":\"series\",\"title_id\":\"tt0944947\",\"name\":\"Show\",\"poster\":\"\",\"season\":1,\"episode\":3,\"position_ms\":1,\"duration_ms\":0,\"mtime_ms\":5000},"
                + "{\"id\":\"tt0111161\",\"type\":\"movie\",\"title_id\":\"tt0111161\",\"name\":\"Film\",\"poster\":\"\",\"season\":0,\"episode\":0,\"position_ms\":3600000,\"duration_ms\":7200000,\"mtime_ms\":4000}]}";

        mServer.on("/v1/films/library", request -> {
            mMethod.set(request.method);
            return new TinyHttpServer.Response(200, body);
        });

        ImportResult result = client().library();

        assertEquals("GET", mMethod.get());
        assertTrue(result.connected);
        assertEquals(1, result.items.size());
        assertEquals(1000L, result.items.get(0).lastWatched);
        assertEquals(2, result.continueItems.size());

        ImportedItem next = result.continueItems.get(0);

        assertEquals("S01E03", next.episodeLabel());
        assertEquals(0f, next.share(), 0f);
        assertEquals(5000L, next.mtimeMs);
        assertEquals(0.5f, result.continueItems.get(1).share(), 0.001f);
    }

    @Test
    public void libraryOfAnAccountThatIsNotConnectedSaysSo() throws Exception {
        mServer.on("/v1/films/library", request -> new TinyHttpServer.Response(200,
                "{\"connected\":false,\"synced_at\":null,\"items\":[],\"continue\":[]}"));

        assertFalse(client().library().connected);
    }

    @Test
    public void aNonSuccessfulAnswerFailsWithoutTheAddress() throws Exception {
        mServer.on("/v1/films/stremio/status", request -> new TinyHttpServer.Response(500, "boom"));

        try {
            client().status();
            fail("expected an IOException");
        } catch (IOException expected) {
            assertTrue(expected.getMessage().contains("HTTP 500"));
            assertFalse(expected.getMessage().contains(BACKEND));
        }
    }

    @Test
    public void anAnswerThatIsNotJsonFails() throws Exception {
        mServer.on("/v1/films/stremio/status", request -> new TinyHttpServer.Response(200, "<html>nope</html>"));

        try {
            client().status();
            fail("expected an IOException");
        } catch (IOException expected) {
            assertTrue(expected.getMessage().contains("not readable"));
        }
    }


    @Test
    public void catalogsReadTheAddonRowsInStremioOrder() throws Exception {
        String body = "{\"connected\":true,\"synced_at\":123,\"rows\":["
                + "{\"key\":\"0\",\"addon\":\"Cinemeta\",\"name\":\"Popular\",\"type\":\"movie\",\"id\":\"top\",\"has_more\":true,\"next_skip\":100,\"items\":["
                + "{\"id\":\"tt0111161\",\"type\":\"movie\",\"name\":\"Shawshank\",\"poster\":\"http://p/m.jpg\",\"release_info\":\"1994\",\"rating\":\"9.3\"}]},"
                + "{\"key\":\"1\",\"addon\":\"Cinemeta\",\"name\":\"Series\",\"type\":\"series\",\"id\":\"top\",\"has_more\":false,\"next_skip\":0,\"items\":["
                + "{\"id\":\"tt0944947\",\"type\":\"series\",\"name\":\"Show\",\"poster\":\"\",\"release_info\":\"2011\"}]}]}";
        mServer.on("/v1/films/catalogs", request -> {
            mMethod.set(request.method);
            mPath.set(request.path);
            return new TinyHttpServer.Response(200, body);
        });

        UtubotStremioClient.CatalogsResult result = client().catalogs();

        assertEquals("GET", mMethod.get());
        assertEquals("/v1/films/catalogs", mPath.get());
        assertTrue(result.connected);
        assertEquals(123L, result.syncedAt);
        assertEquals(2, result.rows.size());

        UtubotStremioClient.CatalogRow first = result.rows.get(0);

        assertEquals("0", first.key);
        assertEquals("Popular", first.name);
        assertTrue(first.hasMore);
        assertEquals(100, first.nextSkip);
        assertEquals("Shawshank", first.items.get(0).name);
        assertEquals("1994", first.items.get(0).year());
        assertFalse(first.items.get(0).isSeries());
        assertTrue(result.rows.get(1).items.get(0).isSeries());
    }

    @Test
    public void aRefreshAsksTheServerToReadTheAddonsAgain() throws Exception {
        java.util.concurrent.atomic.AtomicReference<String> query = new java.util.concurrent.atomic.AtomicReference<>();
        mServer.on("/v1/films/catalogs", request -> {
            query.set(request.query);
            return new TinyHttpServer.Response(200, "{\"connected\":false,\"rows\":[]}");
        });

        client().catalogs(true);

        assertEquals("refresh=1", query.get());
    }

    @Test
    public void aCatalogPageNamesTheRowAndTheSkip() throws Exception {
        java.util.concurrent.atomic.AtomicReference<String> query = new java.util.concurrent.atomic.AtomicReference<>();
        mServer.on("/v1/films/catalogs/page", request -> {
            mPath.set(request.path);
            query.set(request.query);
            return new TinyHttpServer.Response(200,
                    "{\"items\":[{\"id\":\"tt0111161\",\"type\":\"movie\",\"name\":\"Shawshank\"}],\"has_more\":true,\"next_skip\":200}");
        });

        UtubotStremioClient.CatalogPage page = client().catalogPage("3", 100);

        assertEquals("/v1/films/catalogs/page", mPath.get());
        assertEquals("key=3&skip=100", query.get());
        assertEquals(1, page.items.size());
        assertTrue(page.hasMore);
        assertEquals(200, page.nextSkip);
    }

    @Test
    public void anUnreachableBackendFailsWithoutTheAddress() throws Exception {
        int port = mServer.getPort();
        mServer.stop();

        try {
            client().status();
            fail("expected an IOException");
        } catch (IOException expected) {
            assertFalse(expected.getMessage().contains("127.0.0.1"));
        }
    }

    @Test
    public void aBlankAnswerMeansNotConnected() throws Exception {
        mServer.on("/v1/films/stremio/status", request -> new TinyHttpServer.Response(200, "{}"));

        assertFalse(client().status());
    }

    @Test
    public void theImportOfAnEmptyLibraryHasNoItems() throws Exception {
        mServer.on("/v1/films/stremio/import", request -> new TinyHttpServer.Response(200, "{\"watchlist\":0,\"resume\":0,\"watched\":0,\"unmapped\":0,\"items\":[]}"));

        ImportResult result = client().importLibrary();

        assertEquals(0, result.items.size());
        assertTrue(result.items.isEmpty());
    }
}
