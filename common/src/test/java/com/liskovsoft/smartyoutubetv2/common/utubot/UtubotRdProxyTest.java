package com.liskovsoft.smartyoutubetv2.common.utubot;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotRealDebridClient.Stream;

import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import java.io.IOException;
import java.net.InetSocketAddress;
import java.net.Proxy;
import java.util.concurrent.atomic.AtomicInteger;

import okhttp3.OkHttpClient;
import okhttp3.Request;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;
import static org.junit.Assert.fail;

/**
 * Real-Debrid proxy routing: on routes the Real-Debrid client's traffic through the proxy only, unreachable is a clear
 * error with no direct fallback, and only Real-Debrid hosts are proxied in the Stremio client.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotRdProxyTest {
    private TinyHttpServer mDirect;
    private TinyHttpServer mProxy;
    private AtomicInteger mDirectHits;
    private AtomicInteger mProxyHits;

    @Before
    public void setUp() throws IOException {
        UtubotRdProxy.resetForTesting();
        mDirect = new TinyHttpServer();
        mProxy = new TinyHttpServer();
        mDirectHits = new AtomicInteger();
        mProxyHits = new AtomicInteger();
    }

    @After
    public void tearDown() {
        mDirect.stop();
        mProxy.stop();
        UtubotRdProxy.resetForTesting();
    }

    private String directUrl() {
        return "http://127.0.0.1:" + mDirect.getPort();
    }

    private String proxyUrl() {
        return "http://127.0.0.1:" + mProxy.getPort();
    }

    private void serveStreamsThroughProxy() {
        mDirect.on("/", request -> {
            mDirectHits.incrementAndGet();
            return new TinyHttpServer.Response(200, "{\"streams\":[{\"name\":\"direct\",\"url\":\"http://cdn/direct.mkv\"}]}");
        });
        mProxy.on("http://", request -> {
            mProxyHits.incrementAndGet();

            if (request.path.contains("/stream/")) {
                return new TinyHttpServer.Response(200, "{\"streams\":[{\"name\":\"proxied\",\"url\":\"" + directUrl() + "/resolve/x\"}]}");
            }

            if (request.path.contains("/resolve/")) {
                TinyHttpServer.Response response = new TinyHttpServer.Response(302, "");
                response.headers.put("Location", "https://torrentio.strem.fun/videos/downloading_v2.mp4");
                return response;
            }

            return new TinyHttpServer.Response(200, "ok");
        });
    }

    @Test
    public void theProxyAddressIsParsedAndOnlyHttpOrSocks5IsAccepted() {
        UtubotRdProxy.Config http = UtubotRdProxy.of(true, "http://home.example.org:3128", "u", "p");
        assertTrue(http.valid);
        assertEquals(Proxy.Type.HTTP, http.type);
        assertEquals("home.example.org", http.host);
        assertEquals(3128, http.port);

        UtubotRdProxy.Config socks = UtubotRdProxy.of(true, "socks5://192.168.1.5:1080", null, null);
        assertTrue(socks.valid);
        assertEquals(Proxy.Type.SOCKS, socks.type);
        assertEquals("192.168.1.5", socks.host);
        assertEquals(1080, socks.port);

        for (String bad : new String[]{"", "home.example.org:3128", "ftp://home.example.org:3128",
                "http://home.example.org", "http://u:p@home.example.org:3128", "http://home.example.org:3128/path"}) {
            assertFalse(bad, UtubotRdProxy.of(true, bad, null, null).valid);
        }
    }

    @Test
    public void realDebridHostsAreMatchedAndYouTubeOrBackendHostsAreNot() {
        assertTrue(UtubotRdProxy.isRdHost("real-debrid.com"));
        assertTrue(UtubotRdProxy.isRdHost("www.real-debrid.com"));
        assertTrue(UtubotRdProxy.isRdHost("rdeb.io"));
        assertTrue(UtubotRdProxy.isRdHost("cdn.rdeb.io"));
        assertTrue(UtubotRdProxy.isRdHost("debrid.it"));
        assertTrue(UtubotRdProxy.isRdUrl("https://real-debrid.com/d/ABC/file.mkv"));

        assertFalse(UtubotRdProxy.isRdHost("evilreal-debrid.com"));
        assertFalse(UtubotRdProxy.isRdHost("www.youtube.com"));
        assertFalse(UtubotRdProxy.isRdHost("utubot.example.com"));
        assertFalse(UtubotRdProxy.isRdHost(null));
    }

    @Test
    public void allThreeRealDebridRequestsGoThroughTheProxyAndNeverDirect() throws Exception {
        serveStreamsThroughProxy();
        UtubotRdProxy.Config proxy = UtubotRdProxy.of(true, proxyUrl(), null, null);
        UtubotRealDebridClient client = new UtubotRealDebridClient(directUrl() + "/addon", "", proxy);

        assertEquals(1, client.streams("tt1").size());
        assertTrue(client.startDownload(new Stream("x", directUrl() + "/start", 1080, 0)));
        assertTrue(client.resolvesToPlaceholder(new Stream("x", directUrl() + "/resolve/x", 1080, 0)));

        assertEquals(3, mProxyHits.get());
        assertEquals(0, mDirectHits.get());
        assertTrue(UtubotRdProxy.lastError() == null);
    }

    @Test
    public void theProxyOffLeavesTheRealDebridClientDirect() throws Exception {
        serveStreamsThroughProxy();
        UtubotRdProxy.Config proxy = UtubotRdProxy.of(false, proxyUrl(), null, null);

        assertEquals(1, new UtubotRealDebridClient(directUrl() + "/addon", "", proxy).streams("tt1").size());
        assertEquals(1, mDirectHits.get());
        assertEquals(0, mProxyHits.get());
    }

    @Test
    public void anUnreachableProxyShowsTheClearErrorAndNeverCallsDirect() throws Exception {
        TinyHttpServer closed = new TinyHttpServer();
        int closedPort = closed.getPort();
        closed.stop();
        mDirect.on("/", request -> {
            mDirectHits.incrementAndGet();
            return new TinyHttpServer.Response(200, "{\"streams\":[]}");
        });
        UtubotRdProxy.Config proxy = UtubotRdProxy.of(true, "http://127.0.0.1:" + closedPort, "proxyuser", "pa55word");
        UtubotRealDebridClient client = new UtubotRealDebridClient(directUrl() + "/addon", "", proxy);

        try {
            client.streams("tt1");
            fail("expected a proxy error");
        } catch (IOException expected) {
            assertEquals(UtubotRdProxy.UNREACHABLE, expected.getMessage());
            assertFalse(expected.getMessage().contains("proxyuser"));
            assertFalse(expected.getMessage().contains("pa55word"));
        }

        assertEquals(0, mDirectHits.get());
        assertEquals(UtubotRdProxy.UNREACHABLE, UtubotRdProxy.lastError());

        try {
            client.resolvesToPlaceholder(new Stream("x", directUrl() + "/resolve/x", 1080, 0));
            fail("expected a proxy error");
        } catch (IOException expected) {
            assertEquals(UtubotRdProxy.UNREACHABLE, expected.getMessage());
        }

        try {
            client.startDownload(new Stream("x", directUrl() + "/start", 1080, 0));
            fail("expected a proxy error");
        } catch (IOException expected) {
            assertEquals(UtubotRdProxy.UNREACHABLE, expected.getMessage());
        }

        assertEquals(0, mDirectHits.get());
    }

    @Test
    public void anEnabledButInvalidProxyIsAnUnreachableErrorAndNoDirectCall() throws Exception {
        mDirect.on("/", request -> {
            mDirectHits.incrementAndGet();
            return new TinyHttpServer.Response(200, "{\"streams\":[]}");
        });
        UtubotRdProxy.Config proxy = UtubotRdProxy.of(true, "http://home.example.org", null, null);

        try {
            new UtubotRealDebridClient(directUrl() + "/addon", "", proxy).streams("tt1");
            fail("expected a proxy error");
        } catch (IOException expected) {
            assertEquals(UtubotRdProxy.UNREACHABLE, expected.getMessage());
        }

        assertEquals(0, mDirectHits.get());
        assertEquals(UtubotRdProxy.UNREACHABLE, UtubotRdProxy.lastError());
    }

    @Test
    public void optionalProxyCredentialsAreSentOnAChallenge() throws Exception {
        AtomicInteger challenges = new AtomicInteger();
        mProxy.on("http://", request -> {
            mProxyHits.incrementAndGet();
            String auth = request.headers.get("proxy-authorization");

            if (auth == null) {
                challenges.incrementAndGet();
                TinyHttpServer.Response response = new TinyHttpServer.Response(407, "");
                response.headers.put("Proxy-Authenticate", "Basic realm=\"home\"");
                return response;
            }

            assertTrue(auth.startsWith("Basic "));
            return new TinyHttpServer.Response(200, "{\"streams\":[{\"name\":\"proxied\",\"url\":\"http://cdn/x.mkv\"}]}");
        });
        UtubotRdProxy.Config proxy = UtubotRdProxy.of(true, proxyUrl(), "proxyuser", "pa55word");

        assertEquals(1, new UtubotRealDebridClient(directUrl() + "/addon", "", proxy).streams("tt1").size());
        assertEquals(1, challenges.get());
        assertEquals(2, mProxyHits.get());
        assertEquals(0, mDirectHits.get());
    }

    @Test
    public void theStremioClientProxiesRealDebridAddressesOnly() throws Exception {
        UtubotRdProxy.Config proxy = UtubotRdProxy.of(true, proxyUrl(), "proxyuser", "pa55word");
        UtubotStremioClient client = new UtubotStremioClient("http://127.0.0.1:9", "token", proxy);

        OkHttpClient rd = client.client(new Request.Builder().url("https://real-debrid.com/file").build());
        assertEquals(Proxy.Type.HTTP, rd.proxy().type());
        InetSocketAddress address = (InetSocketAddress) rd.proxy().address();
        assertEquals("127.0.0.1", address.getHostString());
        assertEquals(mProxy.getPort(), address.getPort());

        OkHttpClient backend = client.client(new Request.Builder().url("https://utubot.example.com/v1/films/states").build());
        assertEquals(Proxy.Type.DIRECT, backend.proxy().type());

        OkHttpClient youtube = client.client(new Request.Builder().url("https://www.youtube.com/watch?v=x").build());
        assertEquals(Proxy.Type.DIRECT, youtube.proxy().type());
    }
}
