package com.liskovsoft.smartyoutubetv2.common.utubot;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.ShelfList;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.ShelfVideo;

import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import java.io.IOException;
import java.util.concurrent.atomic.AtomicReference;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertTrue;

/**
 * The Later client: the shelf list with its limit and token (GET /v1/shelf).
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotShelfClientTest {
    private static final String TOKEN = "secret-token";
    private static final String VIDEO = "{\"video_id\":\"dQw4w9WgXcQ\",\"title\":\"A video\"," +
            "\"thumbnail\":\"https://i.ytimg.com/vi/dQw4w9WgXcQ/mqdefault.jpg\",\"duration_s\":240," +
            "\"state\":\"processing\",\"progress\":0.4,\"summary\":false,\"captions\":false,\"cuts\":true," +
            "\"research\":false,\"updated_at\":1763900000.0}";
    private TinyHttpServer mServer;
    private final AtomicReference<String> mQuery = new AtomicReference<>();
    private final AtomicReference<String> mAuth = new AtomicReference<>();

    @Before
    public void start() throws IOException {
        mServer = new TinyHttpServer();
        mServer.on("/v1/shelf", request -> {
            mAuth.set(request.headers.get("authorization"));
            mQuery.set(request.query);

            return new TinyHttpServer.Response(200,
                    "{\"groups\":[{\"state\":\"waiting\",\"videos\":[]},{\"state\":\"processing\",\"videos\":[" + VIDEO + "]}]}");
        });
    }

    @After
    public void stop() {
        mServer.stop();
    }

    private String base() {
        return "http://127.0.0.1:" + mServer.getPort() + "/";
    }

    @Test
    public void shelfReadsTheGroupsWithTheToken() throws IOException {
        ShelfList list = new UtubotClient(base(), TOKEN).shelf(50);

        assertEquals(2, list.groups.size());
        assertTrue(list.groups.get(0).videos.isEmpty());
        ShelfVideo video = list.groups.get(1).videos.get(0);
        assertEquals("dQw4w9WgXcQ", video.videoId);
        assertEquals("A video", video.title);
        assertEquals(240, video.durationS);
        assertEquals(0.4, video.progress, 0.0);
        assertTrue(video.cuts);
        assertEquals("limit=50", mQuery.get());
        assertEquals("Bearer " + TOKEN, mAuth.get());
    }

    @Test
    public void aZeroLimitUsesTheBackendsDefault() throws IOException {
        new UtubotClient(base(), TOKEN).shelf(0);

        assertEquals("", mQuery.get());
    }
}
