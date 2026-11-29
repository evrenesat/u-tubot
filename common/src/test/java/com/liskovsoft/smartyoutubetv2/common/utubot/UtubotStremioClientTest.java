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
    public void theCatalogCallsCarryTheDeviceTokenToo() throws Exception {
        AtomicReference<String> auth = new AtomicReference<>();
        AtomicReference<String> query = new AtomicReference<>();
        mServer.on("/v1/films/catalog", request -> {
            auth.set(request.headers.get("authorization"));

            if (request.path.endsWith("/catalogs")) {
                return new TinyHttpServer.Response(200, "{\"connected\":true,\"rows\":[{\"key\":\"0:movie:top\",\"title\":\"Popular - Movies\","
                        + "\"addon\":\"Cinemeta\",\"pageable\":true},{\"key\":\"1:movie:docs\",\"title\":\"Docs\",\"addon\":\"D\",\"pageable\":false}]}");
            }

            query.set(request.query);
            return new TinyHttpServer.Response(200, "{\"items\":[{\"id\":\"tt1\",\"type\":\"movie\",\"name\":\"One\",\"poster\":\"http://p/1.jpg\"}],\"has_more\":true}");
        });

        List<UtubotStremioClient.CatalogRow> rows = client().catalogs();
        assertEquals("Bearer the-token", auth.get());
        assertEquals(2, rows.size());
        assertEquals("Popular - Movies", rows.get(0).title);
        assertTrue(rows.get(0).pageable);
        assertFalse(rows.get(1).pageable);

        auth.set(null);
        UtubotStremioClient.CatalogPage page = client().catalogPage("0:movie:top", 100);

        assertEquals("Bearer the-token", auth.get());
        assertTrue(query.get().contains("skip=100"));
        assertTrue(query.get().contains("key=0%3Amovie%3Atop"));
        assertEquals("One", page.items.get(0).name);
        assertEquals("tt1", page.items.get(0).titleId);
        assertTrue(page.hasMore);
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

    @Test
    public void searchReadsTheAddonsInTheirOrder() throws Exception {
        AtomicReference<String> query = new AtomicReference<>();
        mServer.on("/v1/films/search", request -> {
            query.set(request.query);
            return new TinyHttpServer.Response(200, "{\"items\":["
                    + "{\"id\":\"tt101\",\"type\":\"movie\",\"name\":\"Film One\",\"poster\":\"http://p/1.jpg\",\"year\":\"2020\"},"
                    + "{\"id\":\"tt102\",\"type\":\"series\",\"name\":\"Show One\",\"poster\":\"http://p/2.jpg\",\"year\":\"2021\"},"
                    + "{\"id\":\"tt103\",\"type\":\"movie\",\"name\":\"Film Two\",\"poster\":\"\",\"year\":\"2019\"}],"
                    + "\"has_more\":false}");
        });

        List<UtubotFilmsCatalog.Item> found = client().search("dexter");

        assertTrue(query.get().contains("search=dexter"));
        assertEquals(3, found.size());
        assertEquals("tt101", found.get(0).id);
        assertEquals("movie", found.get(0).type);
        assertEquals("Film One", found.get(0).name);
        assertEquals("2020", found.get(0).year);
        assertEquals("http://p/1.jpg", found.get(0).poster);
        assertFalse(found.get(0).isSeries());
        assertTrue(found.get(1).isSeries());
        assertEquals("tt103", found.get(2).id);
        assertEquals("", found.get(2).poster);
        assertEquals(0, found.get(0).episodes.size());
    }

    @Test
    public void searchCarriesTheDeviceTokenAndUsesAGet() throws Exception {
        AtomicReference<String> auth = new AtomicReference<>();
        mServer.on("/v1/films/search", request -> {
            auth.set(request.headers.get("authorization"));
            mMethod.set(request.method);
            mPath.set(request.path);
            return new TinyHttpServer.Response(200, "{\"items\":[],\"has_more\":false}");
        });

        client().search("dexter");

        assertEquals("Bearer the-token", auth.get());
        assertEquals("GET", mMethod.get());
        assertEquals("/v1/films/search", mPath.get());
    }

    @Test
    public void searchOfAnEmptyResultHasNoItems() throws Exception {
        mServer.on("/v1/films/search", request -> new TinyHttpServer.Response(200, "{\"items\":[],\"has_more\":false}"));

        List<UtubotFilmsCatalog.Item> found = client().search("dexter");

        assertTrue(found.isEmpty());
    }

    @Test
    public void searchWithoutItemsIsEmpty() throws Exception {
        mServer.on("/v1/films/search", request -> new TinyHttpServer.Response(200, "{\"has_more\":false}"));

        List<UtubotFilmsCatalog.Item> found = client().search("dexter");

        assertTrue(found.isEmpty());
    }

    @Test
    public void searchOfANonSuccessfulAnswerFails() throws Exception {
        mServer.on("/v1/films/search", request -> new TinyHttpServer.Response(400, "not connected"));

        try {
            client().search("dexter");
            fail("expected an IOException");
        } catch (IOException expected) {
            assertTrue(expected.getMessage().contains("HTTP 400"));
        }
    }

    @Test
    public void searchOfAnAnswerThatIsNotJsonFails() throws Exception {
        mServer.on("/v1/films/search", request -> new TinyHttpServer.Response(200, "<html>nope</html>"));

        try {
            client().search("dexter");
            fail("expected an IOException");
        } catch (IOException expected) {
            assertTrue(expected.getMessage().contains("not readable"));
        }
    }
}
