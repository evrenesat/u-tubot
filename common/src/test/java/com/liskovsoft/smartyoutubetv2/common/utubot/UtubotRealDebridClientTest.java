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
    public void uncachedEntriesAreNeverListed() throws Exception {
        List<Stream> streams = UtubotRealDebridClient.parseStreams(MIXED);

        assertEquals(2, streams.size());
        assertFalse(streams.get(0).name.contains("download"));
    }

    @Test
    public void uncachedLabelsAreRecognisedAndPlainTitlesAreNot() {
        assertTrue(UtubotRealDebridClient.isUncachedLabel("Torrentio [RD download] 4k"));
        assertTrue(UtubotRealDebridClient.isUncachedLabel("[AD download] x"));
        assertTrue(UtubotRealDebridClient.isUncachedLabel("RD download 4k"));
        assertFalse(UtubotRealDebridClient.isUncachedLabel("Torrentio [RD+] 4k"));
        assertFalse(UtubotRealDebridClient.isUncachedLabel("The Big Download 2160p"));
    }

    private static final UtubotFilmFormat.Device ANY_TV = new UtubotFilmFormat.Device() {
        @Override
        public boolean decodes(UtubotFilmFormat.Codec codec) {
            return true;
        }

        @Override
        public int maxHeight() {
            return 2160;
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

    @Test
    public void aRemuxAndAFileOverTwentyFiveGigabytesAreNotDemotedInSortedFor() {
        Stream remux = new Stream("[RD+] Movie.2160p.BluRay.REMUX.HEVC-GRP", "https://t.example/r", 2160, 20_000_000_000L);
        Stream heavy = new Stream("[RD+] Movie.2160p.WEB.x265-GRP", "https://t.example/h", 2160, 30_000_000_000L);
        Stream hd = new Stream("[RD+] Movie.1080p.WEB.x264-GRP", "https://t.example/c", 1080, 4_000_000_000L);

        List<Stream> sorted = UtubotRealDebridClient.sortedFor(java.util.Arrays.asList(hd, remux, heavy), ANY_TV, UtubotStreamChoice.FILM_SECONDS_DEFAULT);

        assertEquals("https://t.example/h", sorted.get(0).url);
        assertEquals("https://t.example/r", sorted.get(1).url);
        assertEquals("https://t.example/c", sorted.get(2).url);
    }

    @Test
    public void anUncachedEntryIsNeverRankedBestAndGoesLast() {
        Stream uncached = new Stream("[RD download] 4k", "https://t.example/u", 2160, 90_000_000_000L);
        Stream cached = new Stream("[RD+] 1080p", "https://t.example/c", 1080, 4_000_000_000L);

        List<Stream> sorted = UtubotRealDebridClient.sortedFor(java.util.Arrays.asList(uncached, cached), ANY_TV, UtubotStreamChoice.FILM_SECONDS_DEFAULT);

        assertEquals(2, sorted.size());
        assertEquals("https://t.example/c", sorted.get(0).url);
        assertTrue(sorted.get(1).isUncached());
    }

    private static final String FEW = "{\"streams\":[{\"name\":\"Torrentio [RD+] 1080p\",\"title\":\"Movie.1080p\",\"url\":\"https://t.example/resolve/c\"}]}";
    private static final String ALL = "{\"streams\":["
            + "{\"name\":\"Torrentio [RD download] 4k\",\"title\":\"Movie.2160p.REMUX\",\"url\":\"https://t.example/resolve/u1\"},"
            + "{\"name\":\"Torrentio [RD+] 1080p\",\"title\":\"Movie.1080p\",\"url\":\"https://t.example/resolve/c\"},"
            + "{\"name\":\"Torrentio [RD download] 720p\",\"title\":\"Movie.720p\",\"url\":\"https://t.example/resolve/u2\"}]}";

    private void serveHidingAndShowing(AtomicReference<String> paths) {
        mServer.on("/", request -> {
            paths.set((paths.get() == null ? "" : paths.get() + ";") + request.path);

            return new TinyHttpServer.Response(200, request.path.contains("nodownloadlinks") ? FEW : ALL);
        });
    }

    @Test
    public void fewCachedStreamsAddTheUncachedOnesAtTheEndMarked() throws Exception {
        AtomicReference<String> paths = new AtomicReference<>();
        serveHidingAndShowing(paths);
        UtubotRealDebridClient client = new UtubotRealDebridClient(base() + "/debridoptions=nodownloadlinks|realdebrid=K", "");

        List<Stream> list = UtubotRealDebridClient.sortedFor(client.streamsWithUncachedFallback("movie", "tt1", 3), ANY_TV, UtubotStreamChoice.FILM_SECONDS_DEFAULT);

        assertEquals(3, list.size());
        assertFalse(list.get(0).isUncached());
        assertTrue(list.get(1).isUncached() && list.get(2).isUncached());
        assertTrue(list.get(1).chipsLine().startsWith("Not on Real-Debrid yet: starts a download"));
        assertFalse(list.get(0).chipsLine().contains("Not on Real-Debrid"));
        assertEquals("/debridoptions=nodownloadlinks%7Crealdebrid=K/stream/movie/tt1.json;/realdebrid=K/stream/movie/tt1.json", paths.get());
    }

    @Test
    public void enoughCachedStreamsMakeNoSecondRequest() throws Exception {
        AtomicReference<String> paths = new AtomicReference<>();
        serveHidingAndShowing(paths);
        UtubotRealDebridClient client = new UtubotRealDebridClient(base() + "/debridoptions=nodownloadlinks|realdebrid=K", "");

        List<Stream> list = client.streamsWithUncachedFallback("movie", "tt1", 1);

        assertEquals(1, list.size());
        assertEquals("/debridoptions=nodownloadlinks%7Crealdebrid=K/stream/movie/tt1.json", paths.get());
    }

    @Test
    public void aFailedSecondRequestKeepsTheCachedList() throws Exception {
        AtomicReference<String> paths = new AtomicReference<>();
        mServer.on("/", request -> request.path.contains("nodownloadlinks") ? new TinyHttpServer.Response(200, FEW) : new TinyHttpServer.Response(500, "x"));
        UtubotRealDebridClient client = new UtubotRealDebridClient(base() + "/debridoptions=nodownloadlinks|realdebrid=K", "");

        assertEquals(1, client.streamsWithUncachedFallback("movie", "tt1", 3).size());
    }

    @Test
    public void theOptionIsRemovedFromEveryPlaceItCanSit() {
        assertEquals("https://h/realdebrid=K", UtubotRealDebridClient.withoutNoDownloadOption("https://h/debridoptions=nodownloadlinks|realdebrid=K"));
        assertEquals("https://h/realdebrid=K", UtubotRealDebridClient.withoutNoDownloadOption("https://h/realdebrid=K|debridoptions=nodownloadlinks"));
        assertEquals("https://h", UtubotRealDebridClient.withoutNoDownloadOption("https://h/debridoptions=nodownloadlinks"));
        assertEquals(null, UtubotRealDebridClient.withoutNoDownloadOption("https://h/realdebrid=K"));
    }

    @Test
    public void theMergeKeepsTheCachedOrderAndDropsDuplicates() {
        Stream a = new Stream("[RD+] a", "https://t/a", 1080, 0);
        Stream u = new Stream("[RD download] u", "https://t/u", 2160, 0);

        List<Stream> merged = UtubotRealDebridClient.merge(java.util.Arrays.asList(a), java.util.Arrays.asList(u, a));

        assertEquals(2, merged.size());
        assertEquals("https://t/a", merged.get(0).url);
        assertTrue(merged.get(1).isUncached());
    }

    @Test
    public void anUncachedEntryIsNeverChosenByTheAutomaticPick() throws Exception {
        Stream u = new Stream("[RD download] u", "https://t/u", 2160, 0);
        Stream c = new Stream("[RD+] c", "https://t/c", 1080, 0);

        assertEquals(null, UtubotRealDebridClient.firstPlayable(java.util.Arrays.asList(u), 0, s -> false, null));
        assertEquals("https://t/c", UtubotRealDebridClient.firstPlayable(java.util.Arrays.asList(u, c), 0, s -> false, null).url);
    }

    @Test
    public void placeholderVideosAreRecognisedByTheirAddress() {
        assertTrue(UtubotRealDebridClient.isPlaceholderAddress("https://torrentio.strem.fun/videos/downloading_v2.mp4"));
        assertFalse(UtubotRealDebridClient.isPlaceholderAddress("https://real-debrid.example/d/ABC/Movie.mkv"));
        assertFalse(UtubotRealDebridClient.isPlaceholderAddress(null));
    }

    @Test
    public void thePlayerPassesOverPlaceholdersToTheNextStream() throws Exception {
        List<Stream> list = java.util.Arrays.asList(new Stream("a", "https://t.example/a", 2160, 0), new Stream("b", "https://t.example/b", 1080, 0),
                new Stream("c", "https://t.example/c", 720, 0));
        int[] skipped = {0};

        Stream pick = UtubotRealDebridClient.firstPlayable(list, 0, s -> !s.url.endsWith("/c"), () -> skipped[0]++);

        assertEquals("https://t.example/c", pick.url);
        assertEquals(2, skipped[0]);
        assertEquals(null, UtubotRealDebridClient.firstPlayable(list, 0, s -> true, null));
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

    @Test
    public void everyStreamRowShowsASizeWhenOneIsKnown() {
        Stream bytes = new Stream("Movie 2160p", "https://h/a", 2160, 11L * 1024 * 1024 * 1024);
        Stream described = new Stream("Torrentio 4k Movie 2160p \uD83D\uDCBE 61.4 GB", "https://h/b", 2160, 0);
        Stream tera = new Stream("Remux \uD83D\uDCBE 1.2 TB", "https://h/c", 2160, 0);
        Stream unknown = new Stream("Movie 1080p", "https://h/d", 1080, 0);

        assertTrue(bytes.chipsLine().endsWith("11.0 GB"));
        assertTrue(described.chipsLine().endsWith("61.4 GB"));
        assertTrue(described.display().endsWith("[61.4 GB]"));
        assertEquals(Math.round(1.2 * 1024L * 1024 * 1024 * 1024), tera.shownSizeBytes());
        assertEquals(0, described.sizeBytes);
        assertEquals(0, unknown.shownSizeBytes());
        assertFalse(unknown.chipsLine().contains("GB"));
    }
}
