package com.liskovsoft.smartyoutubetv2.common.utubot;

import org.junit.After;
import org.junit.Test;

import static org.junit.Assert.assertEquals;

public class UtubotStreamLengthTest {
    private static final long CATALOGUE = 6_000_000;

    @Test
    public void theLengthThePlayerSawForThisReleaseWins() {
        assertEquals(5_700_000, UtubotStreamLength.resolve(5_700_000, "u", CATALOGUE, url -> 5_650_000));
    }

    @Test
    public void withoutOneTheFilesOwnHeaderIsRead() {
        assertEquals(5_650_000, UtubotStreamLength.resolve(0, "u", CATALOGUE, url -> 5_650_000));
    }

    @Test
    public void withoutEitherTheCatalogueRuntimeIsTheLastResort() {
        assertEquals(CATALOGUE, UtubotStreamLength.resolve(0, "u", CATALOGUE, url -> 0));
        assertEquals(0, UtubotStreamLength.resolve(0, "u", 0, null));
    }

    @After
    public void resetTheProxy() {
        UtubotRdProxy.setCurrent(UtubotRdProxy.Config.NONE);
    }

    @Test
    public void withAProxySetThePlatformNeverReadsTheFilmAddress() throws Exception {
        UtubotRdProxy.setCurrent(UtubotRdProxy.Config.of("http://home.example:3128", "", ""));
        java.util.concurrent.atomic.AtomicInteger hits = new java.util.concurrent.atomic.AtomicInteger();

        TinyHttpServer origin = new TinyHttpServer();

        try {
            origin.on("/", request -> {
                hits.incrementAndGet();

                return new TinyHttpServer.Response(200, "x");
            });

            assertEquals(0, UtubotStreamLength.platformProbe().durationMs("http://127.0.0.1:" + origin.getPort() + "/f.mkv"));
        } finally {
            origin.stop();
        }

        assertEquals(0, hits.get());
    }
}
