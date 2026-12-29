package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.app.Activity;

import com.liskovsoft.mediaserviceinterfaces.data.MediaItemFormatInfo;
import com.liskovsoft.mediaserviceinterfaces.data.MediaSubtitle;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotClientCaptions.Pick;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.ClientCaptionTrack;

import org.json.JSONObject;
import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import java.io.IOException;
import java.lang.reflect.Proxy;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;
import java.util.function.BooleanSupplier;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotClientCaptionsTest {
    private static final String BASE = "https://timedtext.example.invalid/api/timedtext?v=abc&lang=%s";
    private static final String TOKEN = "secret-token";
    private static final String NO_TRACKS_VIDEO = "noTrackVid1";
    private static final int WAIT_MS = 5000;
    private static final int QUIET_MS = 300;
    private TinyHttpServer mServer;
    private Activity mActivity;
    private UtubotSettings mSettings;
    private final AtomicInteger mReports = new AtomicInteger();

    @Before
    public void reset() {
        UtubotClientCaptions.forgetAll();
        UtubotClientCaptions.resetCounts();
        mReports.set(0);
    }

    @After
    public void stop() {
        if (mServer != null) {
            mServer.stop();
        }

        if (mSettings != null) {
            mSettings.setUrl("");
            mSettings.setToken("");
        }
    }

    private static MediaSubtitle track(String lang, String type, String suffix) {
        return new MediaSubtitle() {
            @Override public String getBaseUrl() { return String.format(BASE, lang) + suffix; }
            @Override public boolean isTranslatable() { return true; }
            @Override public String getLanguageCode() { return lang; }
            @Override public String getVssId() { return ("asr".equals(type) ? "a." : ".") + lang; }
            @Override public String getName() { return lang + " name"; }
            @Override public String getMimeType() { return null; }
            @Override public String getCodecs() { return null; }
            @Override public String getType() { return type; }
        };
    }

    @Test
    public void picksTheOriginalAutomaticTrackAndTheUsersLanguageOnly() {
        List<MediaSubtitle> all = Arrays.asList(
                track("de", "asr", ""), track("de", "asr", "&tlang=en"), track("en", null, ""), track("fr", null, ""), track("de", "asr", "&variant=timing-optimized"));

        List<Pick> picks = UtubotClientCaptions.select(all, "en-US");

        assertEquals(2, picks.size());
        assertEquals("de", picks.get(0).lang);
        assertEquals("auto", picks.get(0).kind);
        assertTrue(picks.get(0).original);
        assertTrue(picks.get(0).url, picks.get(0).url.contains("fmt=json3"));
        assertEquals("en", picks.get(1).lang);
        assertEquals("manual", picks.get(1).kind);
        assertFalse(picks.get(1).original);
    }

    @Test
    public void oneTrackWhenTheOriginalIsTheUsersLanguage() {
        List<Pick> picks = UtubotClientCaptions.select(Arrays.asList(track("en", "asr", ""), track("de", null, "")), "en");

        assertEquals(1, picks.size());
        assertEquals("en", picks.get(0).lang);
        assertTrue(picks.get(0).original);
    }

    @Test
    public void translatedOnlyAndNoTracksPickNothing() {
        assertTrue(UtubotClientCaptions.select(Collections.singletonList(track("en", "asr", "&tlang=de")), "en").isEmpty());
        assertTrue(UtubotClientCaptions.select(null, "en").isEmpty());
        assertTrue(UtubotClientCaptions.select(Collections.emptyList(), "en").isEmpty());
    }

    @Test
    public void authoredTracksOnlyTakeTheFirstAsTheOriginalWhenNoneIsInTheUsersLanguage() {
        List<Pick> picks = UtubotClientCaptions.select(Arrays.asList(track("de", null, ""), track("fr", null, "")), "en");

        assertEquals(1, picks.size());
        assertEquals("de", picks.get(0).lang);
        assertEquals("manual", picks.get(0).kind);
    }

    @Test
    public void claimsAVideoOncePerSession() {
        assertTrue(UtubotClientCaptions.claim("aaaaaaaaaaa"));
        assertFalse(UtubotClientCaptions.claim("aaaaaaaaaaa"));
        UtubotClientCaptions.release("aaaaaaaaaaa");
        assertTrue(UtubotClientCaptions.claim("aaaaaaaaaaa"));
    }

    @Test
    public void handOverUploadsTheFetchedBodiesAndSkipsOversizedOnes() throws Exception {
        List<MediaSubtitle> all = Arrays.asList(track("de", "asr", ""), track("en", null, ""));
        List<Pick> picks = UtubotClientCaptions.select(all, "en");
        List<ClientCaptionTrack> sent = new ArrayList<>();

        UtubotClientCaptions.handOver("abc", picks, url -> url.contains("lang=de") ? null : "{\"events\":[]}", (id, tracks) -> sent.addAll(tracks));

        assertEquals(1, sent.size());
        assertEquals("en", sent.get(0).lang);
        assertEquals("json3", sent.get(0).format);
    }

    @Test
    public void handOverUploadsNothingWhenNoBodyCame() throws Exception {
        List<Pick> picks = UtubotClientCaptions.select(Collections.singletonList(track("en", "asr", "")), "en");
        AtomicReference<String> sent = new AtomicReference<>();

        UtubotClientCaptions.handOver("abc", picks, url -> "  ", (id, tracks) -> sent.set(id));

        assertEquals(null, sent.get());
    }

    @Test
    public void aFailedFetchPropagatesSoTheCallerCanLogItAndTryAgainNextPlay() {
        List<Pick> picks = UtubotClientCaptions.select(Collections.singletonList(track("en", "asr", "")), "en");

        try {
            UtubotClientCaptions.handOver("abc", picks, url -> {
                throw new IOException("HTTP 429");
            }, (id, tracks) -> { });
            org.junit.Assert.fail("expected the fetch error");
        } catch (IOException expected) {
            assertEquals("HTTP 429", expected.getMessage());
        }
    }

    @Test
    public void aFailedUploadIsRetriedWithAGrowingPauseInTheSamePlayback() throws Exception {
        AtomicInteger calls = new AtomicInteger();
        List<Long> pauses = new ArrayList<>();

        UtubotClientCaptions.uploadWithRetry((id, sent) -> {
            if (calls.incrementAndGet() < 3) {
                throw new IOException("HTTP 503");
            }
        }, "abc", tracks(), 10, ms -> pauses.add(ms));

        assertEquals(3, calls.get());
        assertEquals(Arrays.asList(10L, 20L), pauses);
        assertEquals(1, UtubotClientCaptions.counts().uploads);
        assertEquals(2, UtubotClientCaptions.counts().failures);
        assertEquals(0, UtubotClientCaptions.counts().noTracks);
    }

    @Test
    public void anUploadGivesUpAfterTheLastAttemptAndKeepsTheError() {
        AtomicInteger calls = new AtomicInteger();

        try {
            UtubotClientCaptions.uploadWithRetry((id, sent) -> {
                calls.incrementAndGet();
                throw new IOException("HTTP 500");
            }, "abc", tracks(), 1);
            org.junit.Assert.fail("expected the last error");
        } catch (IOException expected) {
            assertEquals("HTTP 500", expected.getMessage());
        }

        assertEquals(UtubotClientCaptions.MAX_UPLOAD_ATTEMPTS, calls.get());
        assertEquals(0, UtubotClientCaptions.counts().uploads);
        assertEquals(UtubotClientCaptions.MAX_UPLOAD_ATTEMPTS, UtubotClientCaptions.counts().failures);
    }

    @Test
    public void aFirstTryThatWorksIsNotRetried() throws Exception {
        AtomicInteger calls = new AtomicInteger();

        UtubotClientCaptions.uploadWithRetry((id, sent) -> calls.incrementAndGet(), "abc", tracks(), 1);

        assertEquals(1, calls.get());
        assertEquals(1, UtubotClientCaptions.counts().uploads);
        assertEquals(0, UtubotClientCaptions.counts().failures);
    }

    @Test
    public void aRefusalFromTheServerIsNotRetried() {
        AtomicInteger calls = new AtomicInteger();
        List<Long> pauses = new ArrayList<>();

        try {
            UtubotClientCaptions.uploadWithRetry((id, sent) -> {
                calls.incrementAndGet();
                throw new UtubotClient.HttpException(400, "HTTP 400");
            }, "abc", tracks(), 10, ms -> pauses.add(ms));
            org.junit.Assert.fail("expected the refusal");
        } catch (IOException expected) {
            assertEquals(400, ((UtubotClient.HttpException) expected).code);
        }

        assertEquals(1, calls.get());
        assertTrue(pauses.isEmpty());
        assertEquals(1, UtubotClientCaptions.counts().failures);
    }

    @Test
    public void aServerErrorIsRetried() {
        AtomicInteger calls = new AtomicInteger();
        List<Long> pauses = new ArrayList<>();

        try {
            UtubotClientCaptions.uploadWithRetry((id, sent) -> {
                calls.incrementAndGet();
                throw new UtubotClient.HttpException(503, "HTTP 503");
            }, "abc", tracks(), 10, ms -> pauses.add(ms));
            org.junit.Assert.fail("expected the last error");
        } catch (IOException expected) {
            assertEquals(503, ((UtubotClient.HttpException) expected).code);
        }

        assertEquals(UtubotClientCaptions.MAX_UPLOAD_ATTEMPTS, calls.get());
        assertEquals(Arrays.asList(10L, 20L), pauses);
        assertEquals(UtubotClientCaptions.MAX_UPLOAD_ATTEMPTS, UtubotClientCaptions.counts().failures);
    }

    @Test
    public void aVideoWithNoSubtitleListIsReportedOncePerSession() throws Exception {
        AtomicReference<String> body = new AtomicReference<>();
        serveCaptions(NO_TRACKS_VIDEO, body);
        pointAtBackend();

        UtubotClientCaptions.onFormatInfo(mActivity, NO_TRACKS_VIDEO, formatInfo(null), "en");
        await(() -> mReports.get() > 0);
        UtubotClientCaptions.onFormatInfo(mActivity, NO_TRACKS_VIDEO, formatInfo(Collections.emptyList()), "en");
        Thread.sleep(QUIET_MS);

        assertEquals(1, mReports.get());
        JSONObject sent = new JSONObject(body.get());
        assertEquals(0, sent.getJSONArray("tracks").length());
        assertTrue(sent.getBoolean("none"));
        assertEquals(1, UtubotClientCaptions.counts().noTracks);
    }

    @Test
    public void aVideoWithTracksButNoPickIsNotReported() throws Exception {
        AtomicReference<String> body = new AtomicReference<>();
        serveCaptions(NO_TRACKS_VIDEO, body);
        pointAtBackend();

        UtubotClientCaptions.onFormatInfo(mActivity, NO_TRACKS_VIDEO,
                formatInfo(Collections.singletonList(track("en", "asr", "&tlang=de"))), "en");
        Thread.sleep(QUIET_MS);

        assertEquals(0, mReports.get());
        assertEquals(0, UtubotClientCaptions.counts().noTracks);

        // The picker's empty choice claims nothing: the same video is still up for a report of its own
        UtubotClientCaptions.onFormatInfo(mActivity, NO_TRACKS_VIDEO, formatInfo(null), "en");
        await(() -> mReports.get() > 0);
        assertEquals(1, mReports.get());
    }

    private static List<ClientCaptionTrack> tracks() {
        return Collections.singletonList(new ClientCaptionTrack("en", "auto", "English", "json3", "{\"events\":[]}", true));
    }

    /** Answers the caption upload of one video with what the backend answers for a video with no captions */
    private void serveCaptions(String videoId, AtomicReference<String> body) throws IOException {
        mServer = new TinyHttpServer();
        mServer.on("/v1/videos/" + videoId + "/captions/client", request -> {
            mReports.incrementAndGet();
            body.set(request.body);
            return new TinyHttpServer.Response(200, "{\"stored\":false,\"reason\":\"no_captions\"}");
        });
    }

    private void pointAtBackend() {
        mActivity = Robolectric.buildActivity(Activity.class).setup().get();
        mSettings = UtubotSettings.instance(mActivity);
        mSettings.setUrl("http://127.0.0.1:" + mServer.getPort());
        mSettings.setToken(TOKEN);
    }

    /** The player's answer, with only what {@code onFormatInfo} reads */
    private static MediaItemFormatInfo formatInfo(List<MediaSubtitle> subtitles) {
        return (MediaItemFormatInfo) Proxy.newProxyInstance(MediaItemFormatInfo.class.getClassLoader(),
                new Class<?>[]{MediaItemFormatInfo.class}, (self, method, args) -> {
                    String name = method.getName();

                    if ("getSubtitles".equals(name)) {
                        return subtitles;
                    } else if ("hashCode".equals(name)) {
                        return System.identityHashCode(self);
                    } else if ("equals".equals(name)) {
                        return self == args[0];
                    } else if ("toString".equals(name)) {
                        return "formatInfo";
                    }

                    Class<?> type = method.getReturnType();

                    if (type == boolean.class) {
                        return false;
                    } else if (type == int.class) {
                        return 0;
                    } else if (type == long.class) {
                        return 0L;
                    }

                    return null;
                });
    }

    private static void await(BooleanSupplier condition) throws InterruptedException {
        long deadline = System.currentTimeMillis() + WAIT_MS;

        while (!condition.getAsBoolean() && System.currentTimeMillis() < deadline) {
            Thread.sleep(20);
        }
    }

    @Test
    public void clientPostsTheTracksToTheCaptionsClientRouteWithTheToken() throws Exception {
        TinyHttpServer server = new TinyHttpServer();
        AtomicReference<String> seen = new AtomicReference<>();
        AtomicReference<String> auth = new AtomicReference<>();
        server.on("/v1/videos/abc/captions/client", request -> {
            seen.set(request.method + " " + request.body);
            auth.set(request.headers.get("authorization"));
            return new TinyHttpServer.Response(200, "{\"stored\":true,\"reason\":\"stored\"}");
        });

        try {
            boolean stored = new UtubotClient("http://127.0.0.1:" + server.getPort() + "/", TOKEN).uploadCaptions("abc",
                    Collections.singletonList(new ClientCaptionTrack("en", "auto", "English", "json3", "{\"events\":[]}", true)));

            assertTrue(stored);
            assertEquals("Bearer " + TOKEN, auth.get());
            assertTrue(seen.get().startsWith("POST "));
            JSONObject track = new JSONObject(seen.get().substring("POST ".length())).getJSONArray("tracks").getJSONObject(0);
            assertEquals("en", track.getString("lang"));
            assertEquals("auto", track.getString("kind"));
            assertEquals("json3", track.getString("format"));
            assertEquals("{\"events\":[]}", track.getString("body"));
            assertTrue(track.getBoolean("original"));
        } finally {
            server.stop();
        }
    }
}
