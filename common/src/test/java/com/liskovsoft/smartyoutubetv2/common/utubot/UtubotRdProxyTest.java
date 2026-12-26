package com.liskovsoft.smartyoutubetv2.common.utubot;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotRealDebridClient.Stream;

import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import java.io.IOException;
import java.net.Authenticator;
import java.net.InetSocketAddress;
import java.net.PasswordAuthentication;
import java.net.Proxy;
import java.net.ServerSocket;
import java.net.Socket;
import java.util.List;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.atomic.AtomicInteger;

import okhttp3.OkHttpClient;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertSame;
import static org.junit.Assert.assertTrue;
import static org.junit.Assert.fail;

/**
 * Real-Debrid traffic leaves through the owner's proxy and nothing else does; a proxy that is set but unreachable fails the request and is
 * never bypassed. A local server stands in for the home proxy, another for the add-on that a direct connection would reach.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotRdProxyTest {
    private static final String STREAMS = "{\"streams\":[{\"name\":\"RD+ 1080p\",\"url\":\"http://4.download.real-debrid.com/d/f.mkv\"}]}";
    private static final String SECRET = "SECRETKEY123";
    /** Never resolvable: a request for it can only succeed through a proxy that answers for it */
    private static final String ADDON_HOST = "addon.example.invalid";
    private TinyHttpServer mProxyServer;
    private TinyHttpServer mOrigin;
    private final List<String> mProxied = new CopyOnWriteArrayList<>();
    private final AtomicInteger mOriginHits = new AtomicInteger();

    @Before
    public void start() throws IOException {
        mProxyServer = new TinyHttpServer();
        mProxyServer.on("", request -> {
            mProxied.add(request.path);

            return new TinyHttpServer.Response(200, STREAMS);
        });
        mOrigin = new TinyHttpServer();
        mOrigin.on("", request -> {
            mOriginHits.incrementAndGet();

            return new TinyHttpServer.Response(200, STREAMS);
        });
    }

    @After
    public void stop() {
        mProxyServer.stop();
        mOrigin.stop();
        UtubotRdProxy.setCurrent(UtubotRdProxy.Config.NONE);
    }

    private UtubotRdProxy.Config homeProxy() {
        return UtubotRdProxy.Config.of("http://127.0.0.1:" + mProxyServer.getPort(), "", "");
    }

    private static UtubotRdProxy.Config closedProxy() throws IOException {
        int port;

        try (ServerSocket socket = new ServerSocket(0)) {
            port = socket.getLocalPort();
        }

        return UtubotRdProxy.Config.of("http://127.0.0.1:" + port, "", "");
    }

    private String addon() {
        return "http://" + ADDON_HOST + ":8080/" + UtubotRealDebridClient.TOKEN_PLACEHOLDER;
    }

    @Test
    public void realDebridHostsAreMatchedOnALabelBoundary() {
        assertTrue(UtubotRdProxy.isRealDebridHost("real-debrid.com"));
        assertTrue(UtubotRdProxy.isRealDebridHost("4.download.real-debrid.com"));
        assertTrue(UtubotRdProxy.isRealDebridHost("API.Real-Debrid.com."));
        assertTrue(UtubotRdProxy.isRealDebridHost("rdeb.io"));
        assertTrue(UtubotRdProxy.isRealDebridHost("cdn.rdeb.io"));
        assertTrue(UtubotRdProxy.isRealDebridHost("debrid.it"));
        assertTrue(UtubotRdProxy.isRealDebridHost("x.debrid.it"));
        assertTrue(UtubotRdProxy.isRealDebridHost("rdb.so"));
        assertTrue(UtubotRdProxy.isRealDebridHost("x.rdb.so"));

        assertFalse(UtubotRdProxy.isRealDebridHost(null));
        assertFalse(UtubotRdProxy.isRealDebridHost(""));
        assertFalse(UtubotRdProxy.isRealDebridHost("www.youtube.com"));
        assertFalse(UtubotRdProxy.isRealDebridHost("utubot.example.com"));
        assertFalse(UtubotRdProxy.isRealDebridHost("notreal-debrid.com"));
        assertFalse(UtubotRdProxy.isRealDebridHost("real-debrid.com.evil.example"));
        assertFalse(UtubotRdProxy.isRealDebridHost("mydebrid.it"));
        assertFalse(UtubotRdProxy.isRealDebridHost("notrdb.so"));
    }

    @Test
    public void everyFilmStreamGoesThroughTheProxyWhateverItsHost() {
        UtubotRdProxy.Config proxy = UtubotRdProxy.Config.of("http://home.example:3128", "", "");

        // A Real-Debrid link, an add-on redirect, a CDN host the app has never seen and an address that cannot be read at all are all
        // the owner's film traffic: with a proxy set none of them may go direct. Only the film start and the player ask; YouTube and
        // the u-tubot backend never do.
        assertTrue(proxy.routes());
        // set and pointing at nothing (the server said this TV must use the proxy and no address has arrived): it routes, and fails
        assertTrue(UtubotRdProxy.Config.BLOCKED.routes());
        // an address that cannot be read is set too: it routes, and points at nothing
        assertTrue(UtubotRdProxy.Config.of("home.example:3128", "", "").routes());
        assertFalse(UtubotRdProxy.Config.NONE.routes());
    }

    /**
     * The open film is told when the config changes route — not set to set, or the address changes — and no one is told for a refresh
     * of the config it already reads (the settings publish the proxy on every change of theirs).
     */
    @Test
    public void aRouteChangeTellsTheOpenFilmAndAnUnchangedConfigTellsNoOne() throws Exception {
        AtomicInteger changes = new AtomicInteger();
        Runnable listener = changes::incrementAndGet;
        UtubotRdProxy.addRouteChangeListener(listener);

        try {
            UtubotRdProxy.setCurrent(homeProxy()); // not set to set: the route changed
            assertEquals(1, changes.get());
            UtubotRdProxy.setCurrent(UtubotRdProxy.Config.of("http://127.0.0.1:" + mProxyServer.getPort(), "", "")); // the same address again
            assertEquals(1, changes.get());
            UtubotRdProxy.setCurrent(closedProxy()); // another address: the route changed
            assertEquals(2, changes.get());
            UtubotRdProxy.setCurrent(UtubotRdProxy.Config.BLOCKED); // set, pointing at nothing: the route changed
            assertEquals(3, changes.get());
            UtubotRdProxy.setCurrent(UtubotRdProxy.Config.NONE); // set to not set: the route changed
            assertEquals(4, changes.get());
        } finally {
            UtubotRdProxy.removeRouteChangeListener(listener);
        }
    }

    /**
     * The login is not part of the route: the secrets arrive one by one, and a film that plays is not restarted for each of them.
     */
    @Test
    public void aNewLoginAloneIsNotANewRoute() {
        AtomicInteger changes = new AtomicInteger();
        Runnable listener = changes::incrementAndGet;
        UtubotRdProxy.addRouteChangeListener(listener);

        try {
            String url = "http://127.0.0.1:" + mProxyServer.getPort();
            UtubotRdProxy.setCurrent(UtubotRdProxy.Config.of(url, "owner", "pw"));
            assertEquals(1, changes.get());
            UtubotRdProxy.setCurrent(UtubotRdProxy.Config.of(url, "", "")); // the login fields emptied
            assertEquals(1, changes.get());
            UtubotRdProxy.setCurrent(UtubotRdProxy.Config.of("http://owner:pw@127.0.0.1:" + mProxyServer.getPort(), "", "")); // the login inside the address
            assertEquals(1, changes.get());
        } finally {
            UtubotRdProxy.removeRouteChangeListener(listener);
        }
    }

    @Test
    public void theAddressIsReadAsHttpOrSocksWithAPort() {
        Proxy http = UtubotRdProxy.Config.of("http://home.example:3128", "", "").proxy();
        Proxy socks = UtubotRdProxy.Config.of(" socks5://10.0.0.2:1080/ ", "", "").proxy();

        assertEquals(Proxy.Type.HTTP, http.type());
        assertEquals(Proxy.Type.SOCKS, socks.type());
        assertEquals("home.example", ((java.net.InetSocketAddress) http.address()).getHostString());
        assertEquals(1080, ((java.net.InetSocketAddress) socks.address()).getPort());
        assertFalse(UtubotRdProxy.Config.of("", "", "").isSet());
        assertNull(UtubotRdProxy.Config.NONE.proxy());
    }

    @Test
    public void anUnreadableAddressIsStillSetAndPointsAtNothing() {
        for (String bad : new String[]{"home.example:3128", "ftp://home.example:21", "http://home.example", "http://home.example:3128/path", "http://:80"}) {
            UtubotRdProxy.Config config = UtubotRdProxy.Config.of(bad, "", "");

            assertTrue(bad, config.isSet());
            assertEquals(bad, "rd-proxy.invalid", ((java.net.InetSocketAddress) config.proxy().address()).getHostString());
            assertFalse(bad, config.reachable());
        }
    }

    @Test
    public void applyPutsTheClientBehindTheProxyAndLeavesAnotherOneAlone() {
        OkHttpClient behind = UtubotRdProxy.Config.of("http://home.example:3128", "", "").apply(new OkHttpClient.Builder()).build();
        OkHttpClient plain = UtubotRdProxy.Config.NONE.apply(new OkHttpClient.Builder()).build();

        assertNotNull(behind.proxy());
        assertEquals(Proxy.Type.HTTP, behind.proxy().type());
        assertNull(plain.proxy());
    }

    @Test
    public void everyRequestOfTheClientGoesThroughTheProxy() throws Exception {
        UtubotRealDebridClient client = new UtubotRealDebridClient(addon(), SECRET, homeProxy());

        List<Stream> streams = client.streams("tt1");
        assertEquals(1, streams.size());
        assertNull(client.resolvesTo(streams.get(0)));
        assertTrue(client.startDownload(streams.get(0)));

        assertEquals(mProxied.toString(), 3, mProxied.size());
        assertEquals("http://" + ADDON_HOST + ":8080/" + SECRET + "/stream/movie/tt1.json", mProxied.get(0));
        assertEquals(0, mOriginHits.get());
    }

    @Test
    public void theProxyLoginIsSentWhenTheProxyAsksForIt() throws Exception {
        String login = okhttp3.Credentials.basic("owner", "pw");
        AtomicInteger asked = new AtomicInteger();
        mProxyServer.on("", request -> {
            if (!login.equals(request.headers.get("proxy-authorization"))) {
                asked.incrementAndGet();
                TinyHttpServer.Response refusal = new TinyHttpServer.Response(407, "");
                refusal.headers.put("Proxy-Authenticate", "Basic realm=\"rd\"");

                return refusal;
            }

            return new TinyHttpServer.Response(200, STREAMS);
        });
        UtubotRdProxy.Config proxy = UtubotRdProxy.Config.of("http://127.0.0.1:" + mProxyServer.getPort(), "owner", "pw");

        assertEquals(1, new UtubotRealDebridClient(addon(), SECRET, proxy).streams("tt1").size());
        assertEquals(1, asked.get());
    }

    @Test
    public void anHttpsAddonGoesThroughAConnectThatCarriesTheLoginTheProxyDemands() throws Exception {
        TinyConnectProxy proxy = new TinyConnectProxy("owner", "pw");
        String address = "http://127.0.0.1:" + proxy.getPort();

        try {
            // The tunnel is closed after the CONNECT (no TLS server stands behind it), so both calls fail; what the proxy saw is the point
            throughTheProxy(new UtubotRealDebridClient("https://addon.example.invalid", SECRET, UtubotRdProxy.Config.of(address, "", "")));
            throughTheProxy(new UtubotRealDebridClient("https://addon.example.invalid", SECRET, UtubotRdProxy.Config.of(address, "owner", "pw")));

            assertTrue("the proxy saw " + proxy.attempts(), proxy.awaitAttempts(1, 10_000));
            TinyConnectProxy.Attempt refused = proxy.attempts().get(0);
            assertEquals("CONNECT", refused.method);
            assertEquals("addon.example.invalid:443", refused.target);
            assertEquals("", refused.authorization);
            assertEquals("the proxy asks for the login first", 407, refused.answered);

            String login = okhttp3.Credentials.basic("owner", "pw");
            assertTrue("the login never arrived: " + proxy.attempts(), proxy.awaitAuthorization(login, 10_000));
            TinyConnectProxy.Attempt answered = proxy.withAuthorization(login);
            assertEquals("CONNECT", answered.method);
            assertEquals("addon.example.invalid:443", answered.target);
            assertEquals(200, answered.answered);
            assertEquals(0, mOriginHits.get());
        } finally {
            proxy.stop();
        }
    }

    /** One call of the Real-Debrid client through the proxy: it can only end in the closed tunnel */
    private static void throughTheProxy(UtubotRealDebridClient client) {
        try {
            client.streams("tt1");
        } catch (IOException expected) {
            // the proxy answered the CONNECT; the handshake behind it had no server
        }
    }

    @Test
    public void aSocks5ProxyLoginIsAnsweredWhenTheProxyAsksForIt() throws Exception {
        TinySocks5Server server = new TinySocks5Server();

        try {
            UtubotRdProxy.Config proxy = UtubotRdProxy.Config.of("socks5://127.0.0.1:" + server.getPort(), "owner", "pw");
            proxy.apply(new OkHttpClient.Builder()).build(); // puts the platform login in place

            connectThrough(server);

            assertTrue(server.awaitLogin(3_000));
            assertEquals("owner", server.user());
            assertEquals("pw", server.password());
        } finally {
            server.stop();
        }
    }

    @Test
    public void aLoginForAnotherProxyChainsToTheAuthenticatorThatWasThere() throws Exception {
        TinySocks5Server ours = new TinySocks5Server();
        TinySocks5Server other = new TinySocks5Server();

        try {
            // ProxyManager publishes the web proxy's login; our SOCKS login chains to it for any other proxy
            UtubotRdProxy.onWebProxyAuthenticator(new Authenticator() {
                @Override
                protected PasswordAuthentication getPasswordAuthentication() {
                    return new PasswordAuthentication("standin", "x".toCharArray());
                }
            });
            UtubotRdProxy.Config.of("socks5://127.0.0.1:" + ours.getPort(), "owner", "pw").apply(new OkHttpClient.Builder()).build();

            connectThrough(other); // not ours: the login chains to the published web proxy login
            connectThrough(ours); // ours: the Real-Debrid login answers

            assertTrue(ours.awaitLogin(3_000));
            assertTrue(other.awaitLogin(3_000));
            assertEquals("owner", ours.user());
            assertEquals("standin", other.user());
        } finally {
            ours.stop();
            other.stop();
            UtubotRdProxy.onWebProxyAuthenticator(null); // reset the chain target for the next test
        }
    }

    /** Connects through the server's SOCKS5 proxy with an unresolved target, so no DNS is needed; the server never relays */
    private static void connectThrough(TinySocks5Server server) {
        try (Socket socket = new Socket(new Proxy(Proxy.Type.SOCKS, new InetSocketAddress("127.0.0.1", server.getPort())))) {
            socket.connect(InetSocketAddress.createUnresolved("example.invalid", 80), 3_000);
        } catch (IOException ignored) {
        }
    }

    @Test
    public void aProxyThatDoesNotAnswerFailsTheRequestAndNothingGoesDirect() throws Exception {
        String direct = "http://127.0.0.1:" + mOrigin.getPort() + "/" + UtubotRealDebridClient.TOKEN_PLACEHOLDER;
        UtubotRealDebridClient client = new UtubotRealDebridClient(direct, SECRET, closedProxy());

        try {
            client.streams("tt1");
            fail("a direct call would have answered");
        } catch (UtubotRdProxy.UnreachableException expected) {
            assertEquals("Real-Debrid proxy unreachable", expected.getMessage());
            assertTrue(UtubotRdProxy.isUnreachable(expected));
        }

        Stream stream = new Stream("x", "http://127.0.0.1:" + mOrigin.getPort() + "/resolve/x", 1080, 0, false);
        assertNull(client.resolvesTo(stream)); // the check of a clip never leaves direct either
        assertFalse(client.startDownload(stream));
        assertEquals(0, mOriginHits.get());
    }

    @Test
    public void anUnreadableProxyAddressNeverFallsBackToDirect() throws Exception {
        String direct = "http://127.0.0.1:" + mOrigin.getPort() + "/" + UtubotRealDebridClient.TOKEN_PLACEHOLDER;
        UtubotRealDebridClient client = new UtubotRealDebridClient(direct, SECRET, UtubotRdProxy.Config.of("home.example:3128", "", ""));

        try {
            client.streams("tt1");
            fail("a direct call would have answered");
        } catch (UtubotRdProxy.UnreachableException expected) {
            assertFalse(expected.getMessage().contains("home.example"));
        }

        assertEquals(0, mOriginHits.get());
    }

    @Test
    public void aWorkingProxyThatSeesAnAddonErrorIsNotCalledUnreachable() throws Exception {
        mProxyServer.on("", request -> new TinyHttpServer.Response(500, ""));

        try {
            new UtubotRealDebridClient(addon(), SECRET, homeProxy()).streams("tt1");
            fail("the add-on answered 500");
        } catch (IOException expected) {
            assertFalse(UtubotRdProxy.isUnreachable(expected));
            assertTrue(expected.getMessage().contains("HTTP 500"));
        }
    }

    @Test
    public void withoutAProxyTheClientConnectsAsBefore() throws Exception {
        String direct = "http://127.0.0.1:" + mOrigin.getPort() + "/" + UtubotRealDebridClient.TOKEN_PLACEHOLDER;

        assertEquals(1, new UtubotRealDebridClient(direct, SECRET, UtubotRdProxy.Config.NONE).streams("tt1").size());
        assertEquals(1, mOriginHits.get());
        assertEquals(0, mProxied.size());
    }

    @Test
    public void theSettingsKeepTheProxyCurrentAndItFollowsTheSyncedSecrets() {
        UtubotSettings settings = UtubotSettings.instance(RuntimeEnvironment.getApplication());
        settings.setFilmsRdProxyUrl("");
        settings.setFilmsRdProxyUser("");
        settings.setFilmsRdProxyPassword("");
        assertFalse(UtubotRdProxy.current().isSet());

        settings.setSecretValue("films_rd_proxy_url", "socks5://home.example:1080");
        settings.setSecretValue("films_rd_proxy_user", "owner");
        settings.setSecretValue("films_rd_proxy_password", "pw");

        assertTrue(UtubotRdProxy.current().isSet());
        assertEquals(Proxy.Type.SOCKS, UtubotRdProxy.current().proxy().type());
        assertEquals("owner", settings.getSecretValue("films_rd_proxy_user"));

        settings.setSecretValue("films_rd_proxy_url", "");
        assertFalse(UtubotRdProxy.current().isSet());
        settings.setSecretValue("films_rd_proxy_user", "");
        settings.setSecretValue("films_rd_proxy_password", "");
    }

    @Test
    public void theStatusForTheReportNamesTheStateOnly() throws Exception {
        UtubotRdProxy.setCurrent(UtubotRdProxy.Config.NONE);
        assertEquals("off", UtubotRdProxy.status());
        UtubotRdProxy.setCurrent(homeProxy());
        assertEquals("reachable", UtubotRdProxy.status());
        UtubotRdProxy.setCurrent(closedProxy());
        assertEquals("unreachable", UtubotRdProxy.status());
        assertSame(UtubotRdProxy.current(), UtubotRdProxy.current());
    }
}
