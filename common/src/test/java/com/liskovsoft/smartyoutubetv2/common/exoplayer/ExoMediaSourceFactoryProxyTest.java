package com.liskovsoft.smartyoutubetv2.common.exoplayer;

import com.google.android.exoplayer2.C;
import com.google.android.exoplayer2.source.MediaPeriod;
import com.google.android.exoplayer2.source.MediaSource;
import com.google.android.exoplayer2.upstream.DefaultAllocator;
import com.liskovsoft.smartyoutubetv2.common.utubot.TinyConnectProxy;
import com.liskovsoft.smartyoutubetv2.common.utubot.TinyHttpServer;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotRdProxy;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotSettings;

import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import java.io.IOException;
import java.util.List;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.atomic.AtomicInteger;

import okhttp3.Credentials;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertTrue;

/**
 * A film stream is read through the proxy and never direct, whatever its kind: the four media sources the player builds (DASH, HLS,
 * SmoothStreaming and a file the extractor reads) each take the proxied data source, an HTTPS one by a CONNECT that carries the login the
 * proxy demands, and the address the stream would be read from directly sees nothing. Removing the data source override fails these.
 *
 * <p>Only loopback: the proxy and the origin are local servers, and the stream addresses name them.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class ExoMediaSourceFactoryProxyTest {
    private static final String BODY = "not a manifest: a body enough for the request to be made";
    private static final long WAIT_MS = 20_000;
    private TinyHttpServer mProxy;
    private TinyHttpServer mOrigin;
    private final List<String> mProxied = new CopyOnWriteArrayList<>();
    private final AtomicInteger mOriginHits = new AtomicInteger();
    private ExoMediaSourceFactory mFactory;
    private UtubotSettings mSettings;
    private MediaSource.SourceInfoRefreshListener mListener;

    @Before
    public void start() throws IOException {
        mProxy = new TinyHttpServer();
        mProxy.on("", request -> {
            mProxied.add(request.path);

            return new TinyHttpServer.Response(200, BODY);
        });
        mOrigin = new TinyHttpServer();
        mOrigin.on("", request -> {
            mOriginHits.incrementAndGet();

            return new TinyHttpServer.Response(200, BODY);
        });
        mFactory = new ExoMediaSourceFactory(RuntimeEnvironment.getApplication());
        mSettings = UtubotSettings.instance(RuntimeEnvironment.getApplication());
        mListener = (source, timeline, manifest) -> {
        };
    }

    @After
    public void stop() {
        mProxy.stop();
        mOrigin.stop();
        useProxy("", "", "");
    }

    /** The proxy as the owner's TV holds it: the settings publish it to {@link UtubotRdProxy} (see {@code UtubotSettings#refreshRdProxy}) */
    private void useProxy(String url, String user, String password) {
        mSettings.setFilmsRdProxyUrl(url);
        mSettings.setFilmsRdProxyUser(user);
        mSettings.setFilmsRdProxyPassword(password);
    }

    @Test
    public void everyFilmSourceBranchReadsThroughTheProxyAndTheOriginSeesNothing() throws Exception {
        useProxy("http://127.0.0.1:" + mProxy.getPort(), "", "");

        for (String name : new String[]{"film.mpd", "film.m3u8", "film.ism/manifest", "film.mkv"}) {
            mProxied.clear();
            mOriginHits.set(0);
            open("http://127.0.0.1:" + mOrigin.getPort() + "/" + name);

            assertTrue(name + ": the proxy saw no request", awaitProxied());
            assertEquals(name + ": the origin saw a request", 0, mOriginHits.get());
        }
    }

    /**
     * The film that plays when the proxy arrives (UTB-2555): its first source read the origin direct; the reload builds it again on the
     * route the config holds now, and from then on the origin sees nothing more — every request goes through the proxy.
     */
    @Test
    public void aFilmRebuiltAfterTheProxyArrivesReadsThroughItAndTheOriginSeesNothingMore() throws Exception {
        open("http://127.0.0.1:" + mOrigin.getPort() + "/film.mkv"); // no proxy set: read direct
        assertTrue("the origin saw the first read", awaitOriginHit());

        useProxy("http://127.0.0.1:" + mProxy.getPort(), "", "");
        mProxied.clear();
        int originHits = mOriginHits.get();

        open("http://127.0.0.1:" + mOrigin.getPort() + "/film.mkv"); // the reload: built on the route the config holds now

        assertTrue("the proxy saw the rebuilt source's request", awaitProxied());
        assertEquals("the origin saw nothing more", originHits, mOriginHits.get());
    }

    @Test
    public void anHttpsFilmStreamSendsAConnectThatCarriesTheLoginTheProxyDemands() throws Exception {
        TinyConnectProxy proxy = new TinyConnectProxy("owner", "pw");

        try {
            useProxy("http://127.0.0.1:" + proxy.getPort(), "owner", "pw");
            open("https://4.download.real-debrid.com/d/film.mkv");

            assertTrue("the proxy saw " + proxy.attempts(), proxy.awaitAttempts(1, WAIT_MS));
            TinyConnectProxy.Attempt attempt = proxy.attempts().get(0);
            assertEquals("CONNECT", attempt.method);
            assertEquals("4.download.real-debrid.com:443", attempt.target);
            assertEquals(Credentials.basic("owner", "pw"), attempt.authorization);
            assertEquals("the proxy took the login", 200, attempt.answered);
            assertEquals(0, mOriginHits.get());
        } finally {
            proxy.stop();
        }
    }

    /** The form the owner uses: the login inside the address, the two login fields empty */
    @Test
    public void aLoginInsideTheAddressIsSentToTheProxy() throws Exception {
        TinyConnectProxy proxy = new TinyConnectProxy("owner", "pw");

        try {
            useProxy("http://owner:pw@127.0.0.1:" + proxy.getPort(), "", "");
            open("https://4.download.real-debrid.com/d/film.mkv");

            assertTrue("the proxy saw " + proxy.attempts(), proxy.awaitAttempts(1, WAIT_MS));
            assertEquals(Credentials.basic("owner", "pw"), proxy.attempts().get(0).authorization);
            assertEquals("the proxy took the login", 200, proxy.attempts().get(0).answered);
        } finally {
            proxy.stop();
        }
    }

    /** One film stream opened the way the player opens it: the source is prepared, and a file's period is read */
    private void open(String url) {
        MediaSource source = mFactory.fromProgressiveUrl(url);
        source.prepareSource(mListener, null);

        if (url.endsWith(".mkv")) {
            MediaPeriod period = source.createPeriod(new MediaSource.MediaPeriodId(0), new DefaultAllocator(true, 4_096), C.TIME_UNSET);
            period.prepare(new MediaPeriod.Callback() {
                @Override
                public void onPrepared(MediaPeriod mediaPeriod) {
                }

                @Override
                public void onContinueLoadingRequested(MediaPeriod mediaPeriod) {
                }
            }, C.TIME_UNSET);
        }
    }

    private boolean awaitProxied() throws InterruptedException {
        for (long until = System.currentTimeMillis() + WAIT_MS; System.currentTimeMillis() < until && mProxied.isEmpty(); ) {
            Thread.sleep(20);
        }

        return !mProxied.isEmpty();
    }

    private boolean awaitOriginHit() throws InterruptedException {
        for (long until = System.currentTimeMillis() + WAIT_MS; System.currentTimeMillis() < until && mOriginHits.get() == 0; ) {
            Thread.sleep(20);
        }

        return mOriginHits.get() > 0;
    }
}