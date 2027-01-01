package com.liskovsoft.smartyoutubetv2.tv.utubot;

import android.app.Application;
import android.content.Intent;
import android.webkit.WebView;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotBriefingPage;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotSettings;
import com.liskovsoft.smartyoutubetv2.tv.ui.skin.SkinRegistry;

import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.Shadows;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.ConscryptMode;
import org.robolectric.shadows.ShadowLooper;
import org.robolectric.shadows.ShadowWebView;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.lang.reflect.Field;
import java.net.ServerSocket;
import java.net.Socket;
import java.nio.charset.StandardCharsets;

import static org.junit.Assert.assertTrue;

/**
 * A second show_briefing replaces the open briefing screen's WebView and token and loads the new id.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 33, application = Application.class)
@ConscryptMode(ConscryptMode.Mode.OFF)
public class UtubotBriefingActivityTest {
    private ServerSocket mServer;
    private Thread mServerThread;

    @Before
    public void setUp() throws IOException {
        Application app = RuntimeEnvironment.getApplication();
        SkinRegistry.instance().init(app);
        mServer = new ServerSocket(0, 10, java.net.InetAddress.getByName("127.0.0.1"));
        mServerThread = new Thread(() -> {
            while (!mServer.isClosed()) {
                try (Socket client = mServer.accept()) {
                    BufferedReader reader = new BufferedReader(new InputStreamReader(client.getInputStream()));
                    String requestLine = reader.readLine();
                    String line;
                    int contentLength = 0;
                    while ((line = reader.readLine()) != null && !line.isEmpty()) {
                        if (line.toLowerCase().startsWith("content-length:")) {
                            contentLength = Integer.parseInt(line.substring(line.indexOf(':') + 1).trim());
                        }
                    }
                    for (int i = 0; i < contentLength; i++) {
                        reader.read();
                    }
                    String path = requestLine.split(" ")[1];
                    String[] parts = path.split("/");
                    String id = parts[parts.length - 2];
                    byte[] body = ("{\"token\":\"utbv_" + id + "\",\"expires_in_s\":60,\"url\":\"/b/" + id
                            + "?token=utbv_" + id + "\"}").getBytes(StandardCharsets.UTF_8);
                    OutputStream out = client.getOutputStream();
                    out.write(("HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: "
                            + body.length + "\r\nConnection: close\r\n\r\n").getBytes(StandardCharsets.UTF_8));
                    out.write(body);
                    out.flush();
                } catch (IOException e) {
                    if (!mServer.isClosed()) {
                        break;
                    }
                }
            }
        }, "utubot-briefing-test-server");
        mServerThread.setDaemon(true);
        mServerThread.start();
        UtubotSettings settings = UtubotSettings.instance(app);
        settings.setUrl("http://127.0.0.1:" + mServer.getLocalPort());
        settings.setToken("token");
    }

    @After
    public void tearDown() throws IOException {
        mServer.close();
    }

    private static Intent briefingIntent(Application app, String id) {
        Intent intent = new Intent(app, UtubotBriefingActivity.class);
        intent.putExtra(UtubotBriefingPage.EXTRA_BRIEFING_ID, id);
        return intent;
    }

    private static WebView webViewOf(UtubotBriefingActivity activity) throws Exception {
        Field field = UtubotBriefingActivity.class.getDeclaredField("mWebView");
        field.setAccessible(true);
        return (WebView) field.get(activity);
    }

    private static String waitForLoadedUrl(UtubotBriefingActivity activity, String part) throws Exception {
        for (int i = 0; i < 100; i++) {
            ShadowLooper.shadowMainLooper().idle();
            WebView webView = webViewOf(activity);
            if (webView != null) {
                String url = Shadows.shadowOf(webView).getLastLoadedUrl();
                if (url != null && url.contains(part)) {
                    return url;
                }
            }
            Thread.sleep(50);
        }
        return null;
    }

    @Test
    public void aSecondBriefingReplacesTheOpenOne() throws Exception {
        Application app = RuntimeEnvironment.getApplication();
        UtubotBriefingActivity activity = Robolectric.buildActivity(
                UtubotBriefingActivity.class, briefingIntent(app, "brief-01")).create().get();
        WebView first = webViewOf(activity);
        String firstUrl = waitForLoadedUrl(activity, "/b/brief-01?token=utbv_brief-01");
        assertTrue("first briefing loaded: " + firstUrl, firstUrl != null);

        activity.onNewIntent(briefingIntent(app, "brief-02"));
        ShadowLooper.shadowMainLooper().idle();

        String secondUrl = waitForLoadedUrl(activity, "/b/brief-02?token=utbv_brief-02");
        assertTrue("second briefing loaded: " + secondUrl, secondUrl != null);
        assertTrue(Shadows.shadowOf(first).wasDestroyCalled());
        assertTrue(Shadows.shadowOf(webViewOf(activity)).getLastLoadedUrl().contains("/b/brief-02"));
    }
}
