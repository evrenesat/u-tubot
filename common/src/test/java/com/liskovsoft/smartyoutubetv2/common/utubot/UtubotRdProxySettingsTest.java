package com.liskovsoft.smartyoutubetv2.common.utubot;

import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import java.io.IOException;
import java.net.ServerSocket;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertSame;
import static org.junit.Assert.assertTrue;

/**
 * The proxy the settings hold, and what becomes of an error of a request that went through it: an unreachable proxy is named as such and
 * holds no address, a proxy that answers leaves the error of the request alone (it is Real-Debrid's or the add-on's, not the proxy's).
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotRdProxySettingsTest {
    private TinyHttpServer mProxy;

    @Before
    public void start() throws IOException {
        mProxy = new TinyHttpServer();
    }

    @After
    public void stop() {
        mProxy.stop();
        UtubotRdProxy.setCurrent(UtubotRdProxy.Config.NONE);
    }

    /** A port nothing listens on: a connect to it fails at once */
    private static UtubotRdProxy.Config closedProxy(String user, String password) throws IOException {
        int port;

        try (ServerSocket socket = new ServerSocket(0)) {
            port = socket.getLocalPort();
        }

        return UtubotRdProxy.Config.of("http://127.0.0.1:" + port, user, password);
    }

    @Test
    public void anUnreachableProxyIsNamedAndHoldsNoAddress() throws Exception {
        UtubotRdProxy.Config proxy = closedProxy("owner", "pw");
        IOException error = proxy.classify(new IOException("failed to connect to home.example:3128"));

        assertTrue(error instanceof UtubotRdProxy.UnreachableException);
        assertEquals(UtubotRdProxy.UNREACHABLE, error.getMessage());
        assertFalse(error.getMessage().contains("home.example"));
        assertFalse(error.getMessage().contains("127.0.0.1"));
        assertFalse(error.getMessage().contains("owner"));
        assertTrue(UtubotRdProxy.isUnreachable(error));
    }

    @Test
    public void aProxyTheServerSaidIsRequiredButHasNoAddressIsUnreachableToo() throws Exception {
        IOException error = UtubotRdProxy.Config.BLOCKED.classify(new IOException("the addon could not be reached"));

        assertTrue(error instanceof UtubotRdProxy.UnreachableException);
        assertEquals(UtubotRdProxy.UNREACHABLE, error.getMessage());
    }

    @Test
    public void aWorkingProxyLeavesTheErrorOfTheRequestAlone() throws Exception {
        UtubotRdProxy.Config proxy = UtubotRdProxy.Config.of("http://127.0.0.1:" + mProxy.getPort(), "", "");
        IOException error = new IOException("Addon returned HTTP 500");

        assertSame("the proxy answered, so the failure is the add-on's", error, proxy.classify(error));
    }

    @Test
    public void withoutAProxyTheErrorIsLeftAlone() throws Exception {
        IOException error = new IOException("the addon could not be reached");

        assertSame(error, UtubotRdProxy.Config.NONE.classify(error));
    }

    /**
     * The settings publish the proxy, and a player that builds them before it reads {@link UtubotRdProxy#current()} never sees the
     * process default as "no proxy".
     */
    @Test
    public void theSettingsPublishTheProxyBeforeAPlayerReadsIt() {
        UtubotSettings settings = UtubotSettings.instance(RuntimeEnvironment.getApplication());
        settings.setFilmsRdProxyUrl("http://home.example:3128");
        settings.setFilmsRdProxyUser("owner");
        settings.setFilmsRdProxyPassword("pw");
        UtubotRdProxy.setCurrent(UtubotRdProxy.Config.NONE); // a process that has not built the settings yet

        settings.refreshRdProxy(); // what building them does (UtubotSettings' constructor)

        assertTrue(UtubotRdProxy.current().isSet());
        assertTrue("every film stream goes through it", UtubotRdProxy.current().routes());

        settings.setFilmsRdProxyUrl("");
        settings.setFilmsRdProxyUser("");
        settings.setFilmsRdProxyPassword("");
        assertFalse(UtubotRdProxy.current().isSet());
        assertFalse(UtubotRdProxy.current().routes());
    }
}