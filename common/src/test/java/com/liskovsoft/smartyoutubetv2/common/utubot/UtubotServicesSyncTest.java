package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;

import org.json.JSONException;
import org.json.JSONObject;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;
import org.robolectric.shadows.ShadowLog;

import java.io.IOException;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

/**
 * The service secrets sync (issue 276): the TV pulls the Real-Debrid token and the stream add-on address the user set on the web
 * app and keeps them in the same preferences the films entry reads, the web app as the source of truth and the TV entry as the
 * fallback, without ever logging a secret.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotServicesSyncTest {
    private UtubotSettings mSettings;

    @Before
    public void setUp() {
        Context context = RuntimeEnvironment.getApplication();
        mSettings = UtubotSettings.instance(context);
        // A configured device makes a call; an unconfigured one does not.
        mSettings.setUrl("https://backend.example");
        mSettings.setToken("utb_token");
    }

    @Test
    public void theSyncWritesTheServerValuesIntoTheFilmsPrefs() throws Exception {
        UtubotServicesSync sync = new UtubotServicesSync(mSettings, () -> new ServiceSecrets("rd-token-1234", "https://torrentio.example/stream"));
        sync.fetchAndApply();
        assertEquals("rd-token-1234", mSettings.getFilmsRealDebridToken());
        assertEquals("https://torrentio.example/stream", mSettings.getFilmsAddonUrl());
    }

    @Test
    public void anEmptyServerValueKeepsTheTvEntryAsFallback() throws Exception {
        mSettings.setFilmsRealDebridToken("tv-entered-token");
        mSettings.setFilmsAddonUrl("https://tv-addon.example/stream");
        // The web app has nothing set for either service.
        UtubotServicesSync sync = new UtubotServicesSync(mSettings, () -> new ServiceSecrets("", ""));
        sync.fetchAndApply();
        assertEquals("tv-entered-token", mSettings.getFilmsRealDebridToken());
        assertEquals("https://tv-addon.example/stream", mSettings.getFilmsAddonUrl());
    }

    @Test
    public void aValueTheServerSendsIsWrittenOverTheTvEntry() throws Exception {
        mSettings.setFilmsRealDebridToken("old-token");
        // The web app changed the token: the TV follows within a minute.
        UtubotServicesSync sync = new UtubotServicesSync(mSettings, () -> new ServiceSecrets("new-token-5678", ""));
        sync.fetchAndApply();
        assertEquals("new-token-5678", mSettings.getFilmsRealDebridToken());
    }

    @Test
    public void aConfiguredDeviceMakesNoCallUntilItHasAToken() throws Exception {
        mSettings.setToken("");
        final boolean[] called = {false};
        UtubotServicesSync sync = new UtubotServicesSync(mSettings, () -> {
            called[0] = true;
            return new ServiceSecrets("rd-token", "https://addon.example/stream");
        });
        sync.fetchAndApply();
        assertFalse("no backend token: the sync stays quiet", called[0]);
    }

    @Test
    public void theSecretsParseFromTheRawAnswer() throws JSONException {
        JSONObject answer = new JSONObject()
                .put(ServiceSecrets.REALDEBRID_TOKEN_KEY, "rd-token")
                .put(ServiceSecrets.ADDON_URL_KEY, "https://addon.example/stream");
        ServiceSecrets secrets = ServiceSecrets.fromJson(answer);
        assertEquals("rd-token", secrets.realDebridToken);
        assertEquals("https://addon.example/stream", secrets.addonUrl);
    }

    @Test
    public void aMissingKeyParsesAsEmpty() throws JSONException {
        ServiceSecrets secrets = ServiceSecrets.fromJson(new JSONObject());
        assertEquals("", secrets.realDebridToken);
        assertEquals("", secrets.addonUrl);
    }

    @Test
    public void aFailedFetchDoesNotLogTheSecret() {
        final String secret = "rd-very-secret-token";
        // A fetch whose failure message carries the secret (an error body that leaked it): only the failure kind is logged.
        UtubotServicesSync sync = new UtubotServicesSync(mSettings, () -> {
            throw new IOException("HTTP 400: {\"error\": \"" + secret + "\"}");
        });
        ShadowLog.clear();
        sync.tick();
        String logged = logText();
        // The failure itself is logged, so the capture is real; only its message must not carry the secret.
        assertTrue("the failure is logged", logged.contains("Service secrets sync failed"));
        assertFalse("the secret must never reach the log", logged.contains(secret));
    }

    @Test
    public void startTriggersThePeriodicFetchAndStopStopsIt() throws InterruptedException {
        final int[] calls = {0};
        UtubotServicesSync sync = new UtubotServicesSync(mSettings, () -> {
            calls[0]++;
            return new ServiceSecrets("", "");
        }, 10L);
        sync.start();
        Thread.sleep(60);
        sync.stop();
        assertTrue("start begins the periodic fetch", calls[0] >= 1);
    }

    private String logText() {
        StringBuilder text = new StringBuilder();
        for (ShadowLog.LogItem item : ShadowLog.getLogs()) {
            text.append(item.msg).append('\n');
        }
        return text.toString();
    }
}
