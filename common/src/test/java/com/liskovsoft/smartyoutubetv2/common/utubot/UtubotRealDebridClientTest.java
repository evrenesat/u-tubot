package com.liskovsoft.smartyoutubetv2.common.utubot;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotRealDebridClient.Stream;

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
 * The Real-Debrid spike's Stremio addon client against a local fake addon (no real network): the stream list, direct addresses only, the
 * token placeholder, and failure messages that never quote the addon address.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotRealDebridClientTest {
    private static final String SECRET = "SECRETKEY123";
    private TinyHttpServer mServer;
    private final AtomicReference<String> mPath = new AtomicReference<>();

    @Before
    public void start() throws IOException {
        mServer = new TinyHttpServer();
    }

    @After
    public void stop() {
        mServer.stop();
    }

    private String base() {
        return "http://127.0.0.1:" + mServer.getPort();
    }

    @Test
    public void parsesDirectStreamsAndDropsTorrentOnlyEntries() throws Exception {
        String body = "{\"streams\":["
                + "{\"name\":\"Torrentio\\n4k HDR\",\"title\":\"Film 2160p HEVC\",\"url\":\"https://cdn.example/f.mkv\","
                + "\"behaviorHints\":{\"videoSize\":2147483648}},"
                + "{\"name\":\"torrent\",\"infoHash\":\"abcdef0123456789\"}]}";

        List<Stream> streams = UtubotRealDebridClient.parseStreams(body);

        assertEquals(1, streams.size());
        assertEquals("https://cdn.example/f.mkv", streams.get(0).url);
        assertEquals(2160, streams.get(0).resolution);
        assertEquals(2147483648L, streams.get(0).sizeBytes);
        assertTrue(streams.get(0).display().contains("2.0 GB"));
        assertFalse(streams.get(0).display().contains("cdn.example"));
    }

    @Test
    public void aBareArrayAndABlankAnswerAreAccepted() throws Exception {
        assertEquals(1, UtubotRealDebridClient.parseStreams("[{\"name\":\"Movie 720p\",\"url\":\"http://h/m.mkv\"}]").size());
        assertTrue(UtubotRealDebridClient.parseStreams("  ").isEmpty());
    }

    @Test
    public void nonHttpAddressesAreDropped() throws Exception {
        assertTrue(UtubotRealDebridClient.parseStreams("{\"streams\":[{\"name\":\"x\",\"url\":\"magnet:?xt=1\"}]}").isEmpty());
    }

    @Test
    public void readsTheStreamsFromTheAddonWithAGet() throws Exception {
        mServer.on("/stream/movie/", request -> {
            mPath.set(request.method + " " + request.path);
            return new TinyHttpServer.Response(200, "{\"streams\":[{\"name\":\"Film 1080p\",\"url\":\"http://cdn/film.mkv\"}]}");
        });

        List<Stream> streams = new UtubotRealDebridClient(base() + "/", "").streams(" tt0944947 ");

        assertEquals(1, streams.size());
        assertEquals("GET /stream/movie/tt0944947.json", mPath.get());
    }

    @Test
    public void theTokenReplacesThePlaceholderInTheAddonAddress() throws Exception {
        mServer.on("/", request -> {
            mPath.set(request.path);
            return new TinyHttpServer.Response(200, "{\"streams\":[]}");
        });

        new UtubotRealDebridClient(base() + "/realdebrid=" + UtubotRealDebridClient.TOKEN_PLACEHOLDER, " " + SECRET + " ").streams("tt1");

        assertEquals("/realdebrid=" + SECRET + "/stream/movie/tt1.json", mPath.get());
    }

    @Test
    public void aNonSuccessfulAnswerFailsWithoutTheAddress() throws Exception {
        mServer.on("/", request -> new TinyHttpServer.Response(500, "boom"));

        try {
            new UtubotRealDebridClient(base() + "/" + SECRET, "").streams("tt0000000");
            fail("expected an IOException");
        } catch (IOException expected) {
            assertTrue(expected.getMessage().contains("HTTP 500"));
            assertFalse(expected.getMessage().contains(SECRET));
        }
    }

    @Test
    public void anUnreachableAddonFailsWithoutTheAddress() throws Exception {
        int port = mServer.getPort();
        mServer.stop();

        try {
            new UtubotRealDebridClient("http://127.0.0.1:" + port + "/" + SECRET, "").streams("tt0000000");
            fail("expected an IOException");
        } catch (IOException expected) {
            assertFalse(expected.getMessage().contains(SECRET));
            assertFalse(expected.getMessage().contains("127.0.0.1"));
        }
    }

    @Test
    public void anAnswerThatIsNotAStreamListFails() throws Exception {
        mServer.on("/", request -> new TinyHttpServer.Response(200, "<html>nope</html>"));

        try {
            new UtubotRealDebridClient(base(), "").streams("tt1");
            fail("expected an IOException");
        } catch (IOException expected) {
            assertTrue(expected.getMessage().contains("not a stream list"));
        }
    }

    @Test
    public void aMissingAddonOrIdFailsWithoutANetworkCall() throws Exception {
        try {
            new UtubotRealDebridClient("", "token").streams("tt0000000");
            fail("expected an IOException");
        } catch (IOException expected) {
            assertTrue(expected.getMessage().contains("addon address"));
        }
    }

    @Test
    public void theChipsLineJoinsResolutionFormatAndSize() {
        Stream stream = new Stream("Film 2160p HEVC 10bit DV HDR10 Atmos Blu-ray", "http://cdn/f.mkv", 2160, 2147483648L);

        assertTrue(stream.chipsLine().startsWith("4K"));
        assertTrue(stream.chipsLine().contains("HEVC"));
        assertTrue(stream.chipsLine().contains("10-bit"));
        assertTrue(stream.chipsLine().contains("2.0 GB"));
        assertFalse(stream.chipsLine().contains("cdn.example"));
    }

    @Test
    public void theChipsLineFallsBackToDisplayWhenThereAreNoChips() {
        Stream stream = new Stream("Unnamed", "http://cdn/f.mkv", 0, 0);

        assertEquals("Unnamed", stream.chipsLine());
    }

    private static final String MIXED = "{\"streams\":["
            + "{\"name\":\"Torrentio\\n[RD download]\\n4k\",\"title\":\"Movie.2160p.REMUX\",\"url\":\"https://t.example/resolve/a\",\"behaviorHints\":{\"videoSize\":60000000000}},"
            + "{\"name\":\"Torrentio\\n[RD+] 4k\",\"title\":\"Movie.2160p.WEB\",\"url\":\"https://t.example/resolve/b\",\"behaviorHints\":{\"videoSize\":20000000000}},"
            + "{\"name\":\"Torrentio 1080p\",\"title\":\"Movie.1080p\",\"url\":\"https://t.example/resolve/c\"}]}";

    @Test
    public void uncachedEntriesAreParsedAndFlagged() throws Exception {
        List<Stream> streams = UtubotRealDebridClient.parseStreams(MIXED);

        assertEquals(3, streams.size());
        assertTrue(streams.get(0).isUncached());
        assertTrue(streams.get(0).chipsLine().contains(UtubotRealDebridClient.UNCACHED_NOTE));
        assertFalse(streams.get(1).isUncached());
        assertFalse(streams.get(2).isUncached());
    }

    @Test
    public void uncachedLabelsAreRecognisedAndPlainTitlesAreNot() {
        assertTrue(UtubotRealDebridClient.isUncachedLabel("Torrentio [RD download] 4k"));
        assertTrue(UtubotRealDebridClient.isUncachedLabel("[AD download] x"));
        assertTrue(UtubotRealDebridClient.isUncachedLabel("RD download 4k"));
        assertFalse(UtubotRealDebridClient.isUncachedLabel("Torrentio [RD+] 4k"));
        assertFalse(UtubotRealDebridClient.isUncachedLabel("The Big Download 2160p"));
    }

    @Test
    public void uncachedEntriesComeLastSoTheyAreNeverBest() {
        Stream uncached = new Stream("[RD download] 4k", "https://t.example/u", 2160, 90_000_000_000L);
        Stream cached = new Stream("[RD+] 1080p", "https://t.example/c", 1080, 4_000_000_000L);

        List<Stream> sorted = UtubotRealDebridClient.sortedFor(java.util.Arrays.asList(uncached, cached), device());

        assertEquals(2, sorted.size());
        assertEquals("https://t.example/c", sorted.get(0).url);
        assertTrue(sorted.get(1).isUncached());
    }

    @Test
    public void theSecondRequestStripsOnlyTheDownloadLinksOption() {
        assertEquals("https://torrentio.strem.fun/realdebrid=KEY",
                UtubotRealDebridClient.withoutDownloadLinks("https://torrentio.strem.fun/debridoptions=nodownloadlinks|realdebrid=KEY"));
        assertEquals("https://torrentio.strem.fun/realdebrid=KEY",
                UtubotRealDebridClient.withoutDownloadLinks(
                        "https://torrentio.strem.fun/debridoptions=notorrentlinks,nodownloadlinks|realdebrid=KEY"));
        assertEquals("https://host/?realdebrid=KEY",
                UtubotRealDebridClient.withoutDownloadLinks("https://host/?debridoptions=nodownloadlinks&realdebrid=KEY"));
        assertEquals("https://host/realdebrid=KEY", UtubotRealDebridClient.withoutDownloadLinks("https://host/realdebrid=KEY"));
    }

    @Test
    public void uncachedEntriesAreMergedAtTheEndWithoutDuplicates() {
        Stream cached = new Stream("[RD+] 1080p", "https://t.example/c", 1080, 0);
        Stream uncached = new Stream("[RD download] 4k", "https://t.example/u", 2160, 0);
        Stream cachedAgain = new Stream("[RD+] 720p", "https://t.example/c", 720, 0);

        List<Stream> merged = UtubotRealDebridClient.mergeUncached(java.util.Arrays.asList(cached),
                java.util.Arrays.asList(cachedAgain, uncached, uncached));

        assertEquals(2, merged.size());
        assertEquals("https://t.example/c", merged.get(0).url);
        assertEquals("https://t.example/u", merged.get(1).url);
    }

    @Test
    public void fewerCachedStreamsMakeASecondRequestForTheUncachedOnes() throws Exception {
        java.util.List<String> paths = new java.util.concurrent.CopyOnWriteArrayList<>();
        mServer.on("/debridoptions", request -> {
            paths.add(request.path);
            return new TinyHttpServer.Response(200, "{\"streams\":[{\"name\":\"[RD+] 1080p\",\"url\":\"https://t.example/c\"}]}");
        });
        mServer.on("/realdebrid", request -> {
            paths.add(request.path);
            return new TinyHttpServer.Response(200, "{\"streams\":["
                    + "{\"name\":\"[RD+] 1080p\",\"url\":\"https://t.example/c\"},"
                    + "{\"name\":\"[RD download] 4k\",\"url\":\"https://t.example/u\"}]}");
        });

        List<Stream> streams = new UtubotRealDebridClient(base() + "/debridoptions=nodownloadlinks|realdebrid=" + SECRET, "")
                .streamsWithDownloads(UtubotRealDebridClient.TYPE_MOVIE, "tt1", 3);

        assertEquals(2, streams.size());
        assertEquals("https://t.example/c", streams.get(0).url);
        assertEquals("https://t.example/u", streams.get(1).url);
        assertTrue(streams.get(1).isUncached());
        assertEquals(2, paths.size());
        assertFalse(paths.get(1).contains("debridoptions"));
    }

    @Test
    public void enoughCachedStreamsMakeNoSecondRequest() throws Exception {
        java.util.concurrent.atomic.AtomicInteger requests = new java.util.concurrent.atomic.AtomicInteger();
        mServer.on("/debridoptions", request -> {
            requests.incrementAndGet();
            return new TinyHttpServer.Response(200, "{\"streams\":[{\"name\":\"[RD+] 1080p\",\"url\":\"https://t.example/c\"}]}");
        });

        List<Stream> streams = new UtubotRealDebridClient(base() + "/debridoptions=nodownloadlinks", "")
                .streamsWithDownloads(UtubotRealDebridClient.TYPE_MOVIE, "tt1", 1);

        assertEquals(1, streams.size());
        assertEquals(1, requests.get());
    }

    @Test
    public void aFailedSecondRequestLeavesTheCachedList() throws Exception {
        mServer.on("/debridoptions", request -> new TinyHttpServer.Response(200,
                "{\"streams\":[{\"name\":\"[RD+] 1080p\",\"url\":\"https://t.example/c\"}]}"));
        mServer.on("/realdebrid", request -> new TinyHttpServer.Response(500, "boom"));

        List<Stream> streams = new UtubotRealDebridClient(base() + "/debridoptions=nodownloadlinks|realdebrid=" + SECRET, "")
                .streamsWithDownloads(UtubotRealDebridClient.TYPE_MOVIE, "tt1", 3);

        assertEquals(1, streams.size());
        assertEquals("https://t.example/c", streams.get(0).url);
    }

    @Test
    public void startingADownloadAsksTheStreamAddress() throws Exception {
        mServer.on("/resolve/", request -> {
            mPath.set(request.method + " " + request.path);
            TinyHttpServer.Response response = new TinyHttpServer.Response(302, "");
            response.headers.put("Location", "https://torrentio.strem.fun/videos/downloading_v2.mp4");
            return response;
        });

        new UtubotRealDebridClient(base(), "").startDownload(new Stream("[RD download] x", base() + "/resolve/x", 2160, 0));

        assertEquals("GET /resolve/x", mPath.get());
    }

    @Test
    public void placeholderVideosAreRecognisedByTheirAddress() {
        assertTrue(UtubotRealDebridClient.isPlaceholderAddress("https://torrentio.strem.fun/videos/downloading_v2.mp4"));
        assertFalse(UtubotRealDebridClient.isPlaceholderAddress("https://real-debrid.example/d/ABC/Movie.mkv"));
        assertFalse(UtubotRealDebridClient.isPlaceholderAddress(null));
    }

    @Test
    public void thePlayerPassesOverPlaceholdersToTheNextStream() {
        List<Stream> list = java.util.Arrays.asList(new Stream("a", "https://t.example/a", 2160, 0), new Stream("b", "https://t.example/b", 1080, 0),
                new Stream("c", "https://t.example/c", 720, 0));
        int[] skipped = {0};

        Stream pick = UtubotRealDebridClient.firstPlayable(list, 0, s -> !s.url.endsWith("/c"), () -> skipped[0]++);

        assertEquals("https://t.example/c", pick.url);
        assertEquals(2, skipped[0]);
        assertEquals(null, UtubotRealDebridClient.firstPlayable(list, 0, s -> true, null));

        List<Stream> withUncached = java.util.Arrays.asList(new Stream("[RD download] 4k", "https://t.example/u", 2160, 0),
                new Stream("[RD+] 720p", "https://t.example/c", 720, 0));
        int[] counted = {0};
        Stream cached = UtubotRealDebridClient.firstPlayable(withUncached, 0, s -> false, () -> counted[0]++);

        assertEquals("https://t.example/c", cached.url);
        assertEquals(0, counted[0]);
    }

    @Test
    public void aLinkThatRedirectsToThePlaceholderIsDetected() throws Exception {
        mServer.on("/resolve/", request -> {
            TinyHttpServer.Response response = new TinyHttpServer.Response(302, "");
            response.headers.put("Location", "https://torrentio.strem.fun/videos/downloading_v2.mp4");
            return response;
        });
        mServer.on("/ok/", request -> {
            TinyHttpServer.Response response = new TinyHttpServer.Response(302, "");
            response.headers.put("Location", "https://cdn.example/Movie.mkv");
            return response;
        });
        UtubotRealDebridClient client = new UtubotRealDebridClient(base(), "");

        assertTrue(client.resolvesToPlaceholder(new Stream("x", base() + "/resolve/x", 2160, 0)));
        assertFalse(client.resolvesToPlaceholder(new Stream("y", base() + "/ok/y", 2160, 0)));
    }

    private static UtubotFilmFormat.Device device() {
        return new UtubotFilmFormat.Device() {
            @Override
            public boolean decodes(UtubotFilmFormat.Codec codec) {
                return true;
            }

            @Override
            public boolean decodesDolbyVision() {
                return false;
            }

            @Override
            public boolean displaysHdr10() {
                return true;
            }
        };
    }
}
