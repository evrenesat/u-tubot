package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;
import android.content.SharedPreferences;

import com.liskovsoft.smartyoutubetv2.common.R;

import org.robolectric.RuntimeEnvironment;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;
import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import java.io.IOException;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.atomic.AtomicInteger;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertTrue;

/**
 * The settings sync (ai/WEB_SETTINGS_PLAN.md, T3) against a fake server: no network, no main thread work.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotSettingsSyncTest {
    private static final int KEY_COUNT = UtubotSettingsSync.KEYS.length;
    private Context mContext;
    private UtubotSettings mSettings;
    private SharedPreferences mState;
    private SharedPreferences mCopy;
    private FakeServer mServer;
    private UtubotSettingsSync mSync;
    private long mNow = 1_000_000;

    /** What the real backend does, as far as the sync can tell: resolved values with revisions, results for changes */
    private static final class FakeServer implements UtubotSettingsSync.Transport {
        final Map<String, Object> values = new HashMap<>();
        final Map<String, Integer> revs = new HashMap<>();
        int version = 5;
        boolean isDown;
        int status;
        /** The {@code code} of the settings answer's error body, "" when the answer is not the backend's own */
        String statusCode = "";
        String garbage;
        final List<JSONObject> posts = new ArrayList<>();
        final AtomicInteger gets = new AtomicInteger();
        final Map<String, String> outcomes = new HashMap<>();
        final Map<String, Object> overrides = new HashMap<>();
        Thread lastThread;
        /** What the user has on the server, and its revision; null revision: a server without secrets */
        final Map<String, String> secrets = new HashMap<>();
        Integer secretsRev = 0;
        int secretStatus;
        /** The {@code code} of the secrets answer's error body, "" when the answer is not the backend's own */
        String secretCode = "";
        int secretGets;
        final List<String> secretPuts = new ArrayList<>();
        int lastWaitMs = -1;
        int channel;
        Runnable clockAdvanceOnUnchanged = () -> { };

        @Override
        public String get(int have, int schemaVersion, int waitMs) throws IOException {
            lastThread = Thread.currentThread();
            gets.incrementAndGet();
            lastWaitMs = waitMs;
            check();

            if (have == version) {
                clockAdvanceOnUnchanged.run();
                return "{\"version\":" + version + ",\"unchanged\":true" + (channel > 0 ? ",\"app_channel\":" + channel : "") + "}";
            }

            return document(null);
        }

        @Override
        public String post(JSONObject body) throws IOException {
            lastThread = Thread.currentThread();
            check();
            posts.add(body);
            JSONArray results = new JSONArray();
            JSONArray changes = body.optJSONArray("changes");
            boolean initial = body.optBoolean("initial");

            try {
                for (int i = 0; changes != null && i < changes.length(); i++) {
                    JSONObject change = changes.getJSONObject(i);
                    String key = change.getString("key");
                    String outcome = outcomes.containsKey(key) ? outcomes.get(key) : "applied";

                    if (outcome.equals("applied") && (initial || change.getInt("base_rev") == revs.get(key))) {
                        if (!change.get("value").equals(values.get(key))) {
                            version++;
                            overrides.put(key, change.get("value"));
                            values.put(key, change.get("value"));
                            revs.put(key, version);
                        }
                    }

                    results.put(new JSONObject().put("key", key).put("outcome", outcome));
                }

                return document(results);
            } catch (JSONException e) {
                throw new IOException(e);
            }
        }

        @Override
        public String getSecrets(int have) throws IOException {
            secretGets++;

            if (secretStatus != 0) {
                throw new UtubotClient.HttpException(secretStatus, "HTTP " + secretStatus, secretCode);
            }

            try {
                JSONArray set = new JSONArray(new ArrayList<>(secrets.keySet()));

                if (have == secretsRev) {
                    return new JSONObject().put("rev", secretsRev).put("unchanged", true).put("set", set).toString();
                }

                return new JSONObject().put("rev", secretsRev).put("secrets", new JSONObject(secrets)).put("set", set).toString();
            } catch (JSONException e) {
                throw new IOException(e);
            }
        }

        @Override
        public void putSecret(String name, String value) throws IOException {
            if (secrets.containsKey(name)) {
                throw new UtubotClient.HttpException(409, "HTTP 409");
            }

            secrets.put(name, value);
            secretsRev++;
            secretPuts.add(name);
        }

        private void check() throws IOException {
            if (isDown) {
                throw new IOException("down");
            }

            if (status != 0) {
                throw new UtubotClient.HttpException(status, "HTTP " + status, statusCode);
            }
        }

        private String document(JSONArray results) throws IOException {
            if (garbage != null) {
                return garbage;
            }

            try {
                JSONObject settings = new JSONObject();

                for (Map.Entry<String, Object> entry : values.entrySet()) {
                    settings.put(entry.getKey(), new JSONObject().put("v", entry.getValue()).put("rev", revs.get(entry.getKey())).put("from", "user"));
                }

                JSONObject doc = new JSONObject().put("version", version).put("settings", settings);

                if (secretsRev != null) {
                    doc.put("secrets_rev", secretsRev);
                }

                if (channel > 0) {
                    doc.put("app_channel", channel);
                }

                if (results != null) {
                    doc.put("results", results);
                }

                return doc.toString();
            } catch (JSONException e) {
                throw new IOException(e);
            }
        }
    }

    @Before
    public void setUp() {
        mContext = RuntimeEnvironment.getApplication();
        mSettings = UtubotSettings.instance(mContext);
        StoredSettings.cleared(mSettings).commit();
        mSettings.setChangeListener(null);
        mSettings.setUrl("http://127.0.0.1:9");
        mSettings.setToken("t");
        mState = mContext.getSharedPreferences("test_sync_state", Context.MODE_PRIVATE);
        mCopy = mContext.getSharedPreferences("test_sync_copy", Context.MODE_PRIVATE);
        mState.edit().clear().commit();
        mCopy.edit().clear().commit();
        mServer = new FakeServer();
        resetServerValues();
        build();
    }

    @After
    public void tearDown() {
        UtubotRdProxy.setCurrent(UtubotRdProxy.Config.NONE);
        mSettings.setChangeListener(null);
        StoredSettings.cleared(mSettings).commit();
    }

    private void build() {
        mSync = new UtubotSettingsSync(mSettings, mState, mCopy, mServer, () -> mNow, "1.0");
        mSettings.setChangeListener(mSync::onLocalChange);
    }

    private void resetServerValues() {
        mServer.values.clear();
        mServer.values.put("ai.assess", true);
        mServer.values.put("ai.mark_only", false);
        mServer.values.put("ai.answer_in_menu", true);
        mServer.values.put("ai.summary_panel", false);
        mServer.values.put("ai.panel_delay_ms", 1800);
        mServer.values.put("ai.auto_captions", true);
        mServer.values.put("ai.auto_cuts", false);
        mServer.values.put("ai.wait_ms", 1200);
        mServer.values.put("updates.checks", true);
        mServer.values.put("ai.auto_scroll_speed", 45);
        mServer.values.put("ai.cut_jump", "left_right");
        mServer.values.put("updates.interval_minutes", 5);
        mServer.values.put("updates.development_mode", mSettings.getSyncedValue("development_mode"));
        mServer.values.put("browse.refresh_minutes", 10);

        for (String key : mServer.values.keySet()) {
            mServer.revs.put(key, 0);
        }
    }

    private Map<String, Object> tvValues() {
        Map<String, Object> out = new HashMap<>();

        for (UtubotSettingsSync.Key key : UtubotSettingsSync.KEYS) {
            out.put(key.key, mSettings.getSyncedValue(key.pref));
        }

        return out;
    }

    private void syncFirst() {
        assertEquals(UtubotSettingsSync.Status.SYNCED, mSync.syncOnce());
        assertTrue(mSync.isMigrated());
    }

    @Test
    public void theFirstSyncKeepsEveryValueTheTvHad() {
        mSettings.setAssessEnabled(false);
        mSettings.setMarkOnly(true);
        mSettings.setAnswerInMenuEnabled(false);
        mSettings.setSummaryPanelEnabled(true);
        mSettings.setPanelDelayMs(700);
        mSettings.setAutoCaptionsEnabled(false);
        mSettings.setApplyReadyCutsEnabled(true);
        mSettings.setWaitMs(2500);
        Map<String, Object> before = tvValues();
        // The server holds other values for this user; for a first sync it takes the TV's as the TV's own
        mServer.values.put("ai.summary_panel", true);

        syncFirst();

        assertEquals(before, tvValues());
        int same = 0;

        for (Map.Entry<String, Object> entry : before.entrySet()) {
            if (entry.getValue().equals(mServer.values.get(entry.getKey()))) {
                same++;
            }
        }

        assertEquals(KEY_COUNT, same);
        assertTrue(mServer.posts.get(0).optBoolean("initial"));
        assertEquals(KEY_COUNT, mServer.posts.get(0).optJSONArray("changes").length());
        assertEquals(0, mServer.posts.get(0).optJSONArray("changes").optJSONObject(0).optInt("base_rev"));
    }

    @Test
    public void theFirstSyncFlagsOnlyTheValuesTheUserSet() {
        mSettings.setMarkOnly(true);

        syncFirst();

        JSONArray changes = mServer.posts.get(0).optJSONArray("changes");

        for (int i = 0; i < changes.length(); i++) {
            JSONObject change = changes.optJSONObject(i);
            assertEquals(change.optString("key"), change.optString("key").equals("ai.mark_only"), change.optBoolean("user_set"));
        }
    }

    @Test
    public void theFirstSyncMakesACopyOfTheValuesBeforeAnything() {
        mSettings.setMarkOnly(true);
        mSettings.setPanelDelayMs(700);

        syncFirst();

        assertEquals("true", mCopy.getString("pre.mark_only", null));
        assertEquals("700", mCopy.getString("pre.panel_delay_ms", null));
        mSettings.applyRemote(() -> {
            mSettings.setMarkOnly(false);
            mSettings.setPanelDelayMs(3000);
        });

        assertTrue(mSync.restorePreSyncValues());
        assertEquals(true, mSettings.getSyncedValue("mark_only"));
        assertEquals(700, mSettings.getSyncedValue("panel_delay_ms"));
    }

    @Test
    public void aPulledValueReachesTheGetterAndTheListeners() {
        syncFirst();
        AtomicInteger heard = new AtomicInteger();
        mSettings.addPanelListener(heard::incrementAndGet);
        mServer.values.put("ai.summary_panel", true);
        mServer.revs.put("ai.summary_panel", 9);
        mServer.version = 9;

        assertEquals(UtubotSettingsSync.Status.SYNCED, mSync.syncOnce());

        assertEquals(true, mSettings.getSyncedValue("summary_panel"));
        assertEquals(1, heard.get());
        assertFalse("a pulled value is not sent back", mSync.hasPendingChanges());
        JSONObject report = mServer.posts.get(mServer.posts.size() - 1);
        assertEquals(9, report.optInt("applied_version"));
        assertEquals(0, report.optJSONArray("changes").length());
    }

    @Test
    public void aSettingsVersionMoveTellsThePolicyListenerOnceAndAnUnchangedVersionDoesNot() {
        syncFirst();
        AtomicInteger heard = new AtomicInteger();
        mSync.setPolicyListener(heard::incrementAndGet);

        mServer.version += 10;
        assertEquals(UtubotSettingsSync.Status.SYNCED, mSync.syncOnce());
        assertEquals(1, heard.get());

        mSync.syncOnce();
        assertEquals(1, heard.get());
    }

    @Test
    public void anUnchangedServerCostsOneSmallGet() {
        syncFirst();
        int posts = mServer.posts.size();

        mSync.syncOnce();
        mSync.syncOnce();

        assertEquals(posts, mServer.posts.size());
        assertEquals(2, mServer.gets.get());
    }

    @Test
    public void aLocalChangeIsAppliedBeforeAnyNetworkCall() {
        syncFirst();
        int gets = mServer.gets.get();
        int posts = mServer.posts.size();

        mSettings.setAutoCaptionsEnabled(false);

        assertEquals(false, mSettings.getSyncedValue("auto_captions"));
        assertEquals(gets, mServer.gets.get());
        assertEquals(posts, mServer.posts.size());
        assertTrue(mSync.hasPendingChanges());
    }

    @Test
    public void fiftyOfflineChangesOfOneKeyMakeOneUpload() {
        syncFirst();
        mServer.isDown = true;

        for (int i = 0; i < 50; i++) {
            mSettings.setPanelDelayMs(100 + i);
            assertEquals(UtubotSettingsSync.Status.FAILED, mSync.syncOnce());
        }

        mServer.isDown = false;
        int posts = mServer.posts.size();

        assertEquals(UtubotSettingsSync.Status.SYNCED, mSync.syncOnce());

        assertEquals(posts + 1, mServer.posts.size());
        JSONArray changes = mServer.posts.get(posts).optJSONArray("changes");
        assertEquals(1, changes.length());
        assertEquals(149, changes.optJSONObject(0).optInt("value"));
        assertEquals(0, changes.optJSONObject(0).optInt("base_rev"));
        assertFalse(mSync.hasPendingChanges());
    }

    @Test
    public void theOutboxSurvivesARestart() {
        syncFirst();
        mServer.isDown = true;
        mSettings.setApplyReadyCutsEnabled(true);
        mSync.syncOnce();

        build();
        mServer.isDown = false;

        assertTrue(mSync.hasPendingChanges());
        mSync.syncOnce();
        JSONArray changes = mServer.posts.get(mServer.posts.size() - 1).optJSONArray("changes");
        assertEquals("ai.auto_cuts", changes.optJSONObject(0).optString("key"));
        assertEquals(true, changes.optJSONObject(0).opt("value"));
    }

    @Test
    public void aSupersededAnswerAppliesTheServerValueAndSaysSoOnce() {
        syncFirst();
        mServer.isDown = true;
        mSettings.setSummaryPanelEnabled(true);
        mSync.syncOnce();
        mServer.isDown = false;
        mServer.values.put("ai.summary_panel", false);
        mServer.revs.put("ai.summary_panel", 8);
        mServer.version = 8;
        mServer.outcomes.put("ai.summary_panel", "superseded");

        mSync.syncOnce();

        assertEquals(false, mSettings.getSyncedValue("summary_panel"));
        assertEquals(Arrays.asList("ai.summary_panel"), mSync.takeSuperseded());
        assertTrue(mSync.takeSuperseded().isEmpty());
        assertFalse(mSync.hasPendingChanges());
    }

    @Test
    public void aWaitingLocalChangeIsNotOverwrittenByAPull() {
        syncFirst();
        mServer.isDown = true;
        mSettings.setWaitMs(2000);
        mSync.syncOnce();

        assertEquals(2000, mSettings.getSyncedValue("wait_ms"));
        mServer.isDown = false;
        mServer.values.put("ai.wait_ms", 900);
        mServer.version = 12;
        mServer.revs.put("ai.wait_ms", 12);
        mServer.outcomes.put("ai.wait_ms", "applied");
        // the upload goes first; the server takes it only when the base revision is right
        mSync.syncOnce();

        assertEquals(900, mSettings.getSyncedValue("wait_ms"));
    }

    @Test
    public void aServerThatIsDown404OrAnswersGarbageLeavesEveryValueAsItWas() {
        mSettings.setMarkOnly(true);
        mSettings.setPanelDelayMs(700);
        Map<String, Object> before = tvValues();

        mServer.isDown = true;
        assertEquals(UtubotSettingsSync.Status.FAILED, mSync.syncOnce());
        mServer.isDown = false;
        mServer.status = 401;
        assertEquals(UtubotSettingsSync.Status.FAILED, mSync.syncOnce());
        mServer.status = 500;
        assertEquals(UtubotSettingsSync.Status.FAILED, mSync.syncOnce());
        mServer.status = 0;
        mServer.garbage = "<html>not json";
        assertEquals(UtubotSettingsSync.Status.FAILED, mSync.syncOnce());
        mServer.garbage = "{\"version\":3,\"settings\":{\"ai.mark_only\":{\"v\":\"maybe\",\"rev\":1}}}";
        mSync.syncOnce();

        assertEquals(before, tvValues());
        assertFalse(mSync.isMigrated() && mSync.hasPendingChanges());
    }

    @Test
    public void settingsSwitchedOffOnTheServerRestTheSyncUntilTheConnectionChanges() {
        mServer.status = 404;
        mServer.statusCode = "settings_off";

        assertEquals(UtubotSettingsSync.Status.OFF, mSync.syncOnce());
        int calls = mServer.gets.get() + mServer.posts.size();
        mServer.status = 0;

        assertEquals(UtubotSettingsSync.Status.OFF, mSync.syncOnce());
        assertEquals(calls, mServer.gets.get() + mServer.posts.size());
        mSync.onConnectionChanged();
        assertEquals(UtubotSettingsSync.Status.SYNCED, mSync.syncOnce());
    }

    @Test
    public void anUnpairedTvDoesNotSync() {
        mSettings.setToken("");

        assertEquals(UtubotSettingsSync.Status.NOT_PAIRED, mSync.syncOnce());
        assertEquals(0, mServer.gets.get() + mServer.posts.size());
    }

    @Test
    public void aPulledValueOutsideTheRangeOrOfTheWrongTypeIsIgnored() {
        syncFirst();
        mServer.garbage = "{\"version\":20,\"settings\":{\"ai.panel_delay_ms\":{\"v\":99999999,\"rev\":3},\"ai.mark_only\":{\"v\":7,\"rev\":3}}}";

        mSync.syncOnce();

        assertEquals(1800, mSettings.getSyncedValue("panel_delay_ms"));
        assertEquals(false, mSettings.getSyncedValue("mark_only"));
    }

    @Test
    public void theTvDoesNotChangeBeforeItsFirstSyncJustBecauseSomethingWasSet() {
        mSettings.setMarkOnly(true);

        assertFalse(mSync.hasPendingChanges());
        assertNotNull(mSettings.getSyncedValue("mark_only"));
    }

    // ---- checkpoint 5: the per-TV keys, the schema upgrade and the long poll

    @Test
    public void aPulledPerTvValueReachesItsGetter() {
        syncFirst();
        mServer.values.put("updates.checks", false);
        mServer.values.put("ai.auto_scroll_speed", 60);
        mServer.values.put("ai.cut_jump", "off");
        mServer.values.put("updates.interval_minutes", 60);
        mServer.values.put("updates.development_mode", false);
        mServer.values.put("browse.refresh_minutes", 30);

        for (String key : mServer.values.keySet()) {
            mServer.revs.put(key, 12);
        }

        mServer.version = 12;
        assertEquals(UtubotSettingsSync.Status.SYNCED, mSync.syncOnce());

        assertFalse(mSettings.isUpdateChecksEnabled());
        assertEquals(60, mSettings.getAutoScrollSpeedPxPerSec());
        assertEquals(UtubotSettings.CUT_JUMP_OFF, mSettings.getCutJumpBinding());
        assertEquals(60, mSettings.getUpdateIntervalMinutes());
        assertFalse(mSettings.isDevelopmentMode());
        assertEquals(30, mSettings.getBrowseRefreshMinutes());
        assertFalse("a pulled value is not sent back", mSync.hasPendingChanges());
    }

    @Test
    public void aLocalPerTvChangeGoesToTheOutboxAndIsSentOnce() {
        syncFirst();

        mSettings.setUpdateIntervalMinutes(15);
        mSettings.setCutJumpBinding(UtubotSettings.CUT_JUMP_UP_DOWN);
        mSettings.setUpdateChecksEnabled(false);

        assertTrue(mSync.hasPendingChanges());
        mSync.syncOnce();

        JSONObject upload = mServer.posts.get(mServer.posts.size() - 1);
        Map<String, Object> sent = new HashMap<>();

        for (int i = 0; i < upload.optJSONArray("changes").length(); i++) {
            JSONObject change = upload.optJSONArray("changes").optJSONObject(i);
            sent.put(change.optString("key"), change.opt("value"));
        }

        assertEquals(15, sent.get("updates.interval_minutes"));
        assertEquals("up_down", sent.get("ai.cut_jump"));
        assertEquals(false, sent.get("updates.checks"));
        assertFalse(mSync.hasPendingChanges());
    }

    @Test
    public void aTvThatSyncedBeforeTheNewKeysKeepsItsOwnValuesForThem() {
        // Synced under schema 1: the state has no schema number
        syncFirst();
        mState.edit().remove("migrated_schema").commit();
        // an app of schema 1 had no copy of the newer keys
        SharedPreferences.Editor copy = mCopy.edit();

        for (UtubotSettingsSync.Key key : UtubotSettingsSync.KEYS) {
            if (key.since > 1) {
                copy.remove("pre." + key.pref);
            }
        }

        copy.commit();
        mSettings.applyRemote(() -> {
            mSettings.setUpdateIntervalMinutes(360);
            mSettings.setCutJumpBinding(UtubotSettings.CUT_JUMP_UP_DOWN);
            mSettings.setAutoScrollSpeedPxPerSec(60);
        });
        Map<String, Object> before = tvValues();
        int posts = mServer.posts.size();

        assertEquals(UtubotSettingsSync.Status.SYNCED, mSync.syncOnce());

        assertEquals(before, tvValues());
        JSONObject post = mServer.posts.get(posts);
        assertTrue(post.optBoolean("initial"));
        assertEquals(1, post.optInt("from_schema"));
        assertEquals(UtubotSettingsSync.SCHEMA_VERSION, post.optInt("schema_version"));
        JSONArray changes = post.optJSONArray("changes");
        assertEquals(8, changes.length());

        for (int i = 0; i < changes.length(); i++) {
            JSONObject change = changes.optJSONObject(i);
            boolean set = change.optString("key").equals("updates.interval_minutes") || change.optString("key").equals("ai.cut_jump")
                    || change.optString("key").equals("ai.auto_scroll_speed");
            assertEquals(change.optString("key"), set, change.optBoolean("user_set"));
        }

        assertEquals(UtubotSettingsSync.SCHEMA_VERSION, mState.getInt("migrated_schema", 0));
        assertEquals("360", mCopy.getString("pre.update_interval_minutes", null));
        // It happens once
        int after = mServer.posts.size();
        mSync.syncOnce();
        assertEquals(after, mServer.posts.size());
    }

    @Test
    public void aFreshTvSendsEveryKeyOnItsFirstSyncAndIsAtTheCurrentSchema() {
        syncFirst();

        assertEquals(UtubotSettingsSync.KEYS.length, mServer.posts.get(0).optJSONArray("changes").length());
        assertFalse(mServer.posts.get(0).has("from_schema"));
        assertEquals(UtubotSettingsSync.SCHEMA_VERSION, mState.getInt("migrated_schema", 0));
    }

    @Test
    public void theLongPollReportsAChangeAnUnchangedWaitAndAServerThatAnswersAtOnce() {
        syncFirst();
        mServer.clockAdvanceOnUnchanged = () -> mNow += 20_000;

        assertEquals(UtubotSettingsSync.Watch.HELD, mSync.watch(20_000));
        assertEquals(20_000, mServer.lastWaitMs);

        mServer.clockAdvanceOnUnchanged = () -> mNow += 40;
        assertEquals(UtubotSettingsSync.Watch.ANSWERED_AT_ONCE, mSync.watch(20_000));

        mServer.version++;
        assertEquals(UtubotSettingsSync.Watch.CHANGED, mSync.watch(20_000));
    }

    @Test
    public void theAppChannelCodeOnAnyAnswerIsPassedOn() {
        List<Integer> told = new ArrayList<>();
        mSync.setChannelListener(told::add);
        syncFirst();
        assertTrue("no channel on the server: nothing to tell", told.isEmpty());

        mServer.channel = 120;
        mSync.syncOnce();
        assertEquals("a round that finds the settings unchanged still hears it", Arrays.asList(120), told);

        mServer.channel = 121;
        mServer.clockAdvanceOnUnchanged = () -> mNow += 20_000;
        mSync.watch(20_000);
        assertEquals("the long poll hears it too", Arrays.asList(120, 121), told);
    }

    @Test
    public void theLongPollFailsQuietlyAndTakesNothingIn() {
        assertEquals("not synced yet: no watch", UtubotSettingsSync.Watch.FAILED, mSync.watch(1000));
        syncFirst();
        Map<String, Object> before = tvValues();
        mServer.version += 3;
        mServer.values.put("ai.summary_panel", true);

        assertEquals(UtubotSettingsSync.Watch.CHANGED, mSync.watch(1000));
        assertEquals("the watch only reports; the round applies", before, tvValues());

        mServer.isDown = true;
        assertEquals(UtubotSettingsSync.Watch.FAILED, mSync.watch(1000));
        mServer.isDown = false;
        mServer.status = 404;
        assertEquals(UtubotSettingsSync.Watch.FAILED, mSync.watch(1000));
        assertEquals(UtubotSettingsSync.Status.OFF, mSync.syncOnce());
    }

    // ---- UTB-1228: the proxy assigned to this TV by the server

    private void assignProxy(String url) {
        mServer.secrets.put("films_rd_proxy_url", url);
        mServer.secrets.put("films_rd_proxy_user", "rdhome");
        mServer.secrets.put("films_rd_proxy_password", "pw-CANARY-7731");
        mServer.secrets.put("films_rd_proxy_required", "1");
        mServer.secretsRev = 9;
    }

    @Test
    public void aProxyTheServerAssignsIsAppliedWithoutAPromptAndSurvivesARestart() {
        assignProxy("socks5://home.example:1080");

        syncFirst();

        assertTrue(mSync.secretOffers().isEmpty());
        assertTrue(mSettings.isFilmsRdProxyRequired());
        assertTrue(UtubotRdProxy.current().hasAddress());
        assertEquals("rdhome", mSettings.getFilmsRdProxyUser());
        UtubotRdProxy.setCurrent(UtubotRdProxy.Config.NONE); // a new process starts with nothing
        mSettings.refreshRdProxy();
        assertTrue("applied again from what is stored", UtubotRdProxy.current().hasAddress());
    }

    @Test
    public void aTvTheServerRequiresIsBlockedWhileTheAddressIsMissing() throws Exception {
        mSettings.setFilmsRdProxyUrl("");
        mSettings.setFilmsRdProxyRequired(true);
        TinyHttpServer addon = new TinyHttpServer();
        AtomicInteger hits = new AtomicInteger();

        try {
            addon.on("/", request -> {
                hits.incrementAndGet();

                return new TinyHttpServer.Response(200, "{\"streams\":[]}");
            });

            assertTrue(UtubotRdProxy.current().isSet());
            assertFalse(UtubotRdProxy.current().hasAddress());

            try {
                new UtubotRealDebridClient("http://127.0.0.1:" + addon.getPort() + "/key", "t").streams("movie", "tt0000001");
                org.junit.Assert.fail("a request went out while the proxy was required and missing");
            } catch (IOException e) {
                assertTrue(UtubotRdProxy.isUnreachable(e));
            }
        } finally {
            addon.stop();
            mSettings.setFilmsRdProxyRequired(false);
        }

        assertEquals("nothing went out", 0, hits.get());
    }

    @Test
    public void aPairedTvIsBlockedUntilTheServerHasAnsweredOnce() {
        mSettings.setRdProxyKnown(false);
        assertTrue(UtubotRdProxy.current().isSet());
        assertFalse(UtubotRdProxy.current().hasAddress());

        mServer.isDown = true;
        mSync.syncOnce();
        assertTrue("an unreachable server does not lift it", UtubotRdProxy.current().isSet());

        mServer.isDown = false;
        syncFirst();
        assertFalse("answered, nothing required", UtubotRdProxy.current().isSet());
        assertTrue(mSettings.isRdProxyKnown());
    }

    @Test
    public void aServerWithoutSecretsRequiresNothing() {
        mSettings.setRdProxyKnown(false);
        mServer.secretStatus = 503;
        mServer.secretCode = "secrets_not_set_up";

        syncFirst();

        assertTrue(mSettings.isRdProxyKnown());
        assertFalse(UtubotRdProxy.current().isSet());
    }

    @Test
    public void aGatewayErrorOnTheSecretsKeepsTheTvBlockedUntilTheServerAnswers() {
        mSettings.setRdProxyKnown(false);
        mServer.secretStatus = 503; // a proxy's or a gateway's page: no code of the backend's own

        assertEquals(UtubotSettingsSync.Status.FAILED, mSync.syncOnce());
        assertTrue("still blocked", UtubotRdProxy.current().isSet());
        assertFalse(mSettings.isRdProxyKnown());

        mServer.secretStatus = 0;
        mServer.version++;

        assertEquals(UtubotSettingsSync.Status.SYNCED, mSync.syncOnce());
        assertTrue("asked again, and lifted", mSettings.isRdProxyKnown());
        assertFalse(UtubotRdProxy.current().isSet());
    }

    @Test
    public void anUndecryptableSecretKeepsTheTvBlocked() {
        mSettings.setRdProxyKnown(false);
        mServer.secretStatus = 503;
        mServer.secretCode = "secrets_unreadable";

        assertEquals(UtubotSettingsSync.Status.FAILED, mSync.syncOnce());
        assertTrue("the address may not have arrived", UtubotRdProxy.current().isSet());
        assertFalse(mSettings.isRdProxyKnown());
    }

    @Test
    public void aServerWithSettingsSyncOffLiftsTheBlock() {
        mSettings.setRdProxyKnown(false);
        mServer.status = 404;
        mServer.statusCode = "settings_off";

        assertEquals(UtubotSettingsSync.Status.OFF, mSync.syncOnce());
        assertTrue(mSettings.isRdProxyKnown());
        assertFalse(UtubotRdProxy.current().isSet());
    }

    @Test
    public void aTvWithAFixedServerKeyPlaysFilmsUntilItsUserHasAProxy() {
        mSettings.setRdProxyKnown(false);
        mServer.status = 400;
        mServer.statusCode = "no_device";

        mSync.syncOnce();
        assertFalse("the server keeps nothing for a TV that is not paired", UtubotRdProxy.current().isSet());

        mServer.statusCode = "no_device_proxy";
        mSync.syncOnce();
        assertTrue("it cannot be given the proxy, so it must not go direct", UtubotRdProxy.current().isSet());

        mServer.statusCode = "";
        mSync.syncOnce();
        assertTrue("a 400 without a code lifts nothing", UtubotRdProxy.current().isSet());
    }

    /**
     * The same lift through the real {@link UtubotClient} over real HTTP: the code travels in the backend's own error body
     * (ai/CONTRACT.md), so a client that stops reading it would leave a TV with a fixed server key waiting for the server for good
     * (the install failure of UTB-1228). The film's own fetch then goes out and answers, as the details page needs it to.
     */
    @Test
    public void aFixedKeyTvIsLiftedByTheServersNoDeviceAnswerOverRealHttp() throws Exception {
        TinyHttpServer server = new TinyHttpServer();
        server.on("/v1/device/settings", request ->
                new TinyHttpServer.Response(400,
                        "{\"error\":\"this route is for a paired TV; a browser session or config token has no device\",\"code\":\"no_device\"}"));
        TinyHttpServer addon = new TinyHttpServer();
        AtomicInteger addonHits = new AtomicInteger();
        addon.on("/", request -> {
            addonHits.incrementAndGet();
            return new TinyHttpServer.Response(200,
                    "{\"streams\":[{\"name\":\"1080p\",\"title\":\"Film 1080p\",\"url\":\"https://cdn.example/film.mkv\","
                            + "\"behaviorHints\":{\"videoSize\":1073741824}}]}");
        });

        try {
            mSettings.setRdProxyKnown(false);
            assertTrue("the TV waits for its server before the first answer", UtubotRdProxy.current().isSet());

            UtubotClient client = new UtubotClient("http://127.0.0.1:" + server.getPort(), "happy-path-token").quiet();
            UtubotSettingsSync sync = new UtubotSettingsSync(mSettings, mState, mCopy, new ClientTransport(client), () -> mNow, "1.0");

            assertEquals(UtubotSettingsSync.Status.FAILED, sync.syncOnce());
            assertTrue(mSettings.isRdProxyKnown());
            assertFalse("the server keeps nothing for it, and its user has no proxy", UtubotRdProxy.current().isSet());

            mSettings.setFilmsAddonUrl("http://127.0.0.1:" + addon.getPort());
            List<UtubotRealDebridClient.Stream> streams =
                    new UtubotRealDebridClient(mSettings.getFilmsAddonUrl(), "tok").streams(UtubotRealDebridClient.TYPE_MOVIE, "tt0000001");

            assertEquals(1, streams.size());
            assertEquals("the film's own fetch went out and answered", 1, addonHits.get());
        } finally {
            server.stop();
            addon.stop();
            mSettings.setFilmsAddonUrl("");
        }
    }

    /** The transport the app's runner builds (UtubotSettingsSyncRunner): the real client, its own timeout */
    private static final class ClientTransport implements UtubotSettingsSync.Transport {
        private final UtubotClient mClient;

        ClientTransport(UtubotClient client) {
            mClient = client;
        }

        @Override
        public String get(int have, int schemaVersion, int waitMs) throws IOException {
            return mClient.deviceSettings(have, schemaVersion, waitMs, UtubotSettingsSync.REQUEST_TIMEOUT_MS);
        }

        @Override
        public String post(JSONObject body) throws IOException {
            return mClient.postDeviceSettings(body, UtubotSettingsSync.REQUEST_TIMEOUT_MS);
        }

        @Override
        public String getSecrets(int have) throws IOException {
            return mClient.deviceSecrets(have, UtubotSettingsSync.REQUEST_TIMEOUT_MS);
        }

        @Override
        public void putSecret(String name, String value) throws IOException {
            mClient.putDeviceSecret(name, value, UtubotSettingsSync.REQUEST_TIMEOUT_MS);
        }
    }

    @Test
    public void theLongPollHearsSettingsOffToo() {
        syncFirst();
        mSettings.setRdProxyKnown(false);
        mServer.status = 404;
        mServer.statusCode = "settings_off";

        assertEquals(UtubotSettingsSync.Watch.FAILED, mSync.watch(1000));
        assertTrue(mSettings.isRdProxyKnown());
        assertFalse(UtubotRdProxy.current().isSet());
    }

    @Test
    public void theSecretsRouteSayingNoPairedDeviceLiftsTheBlock() {
        mSettings.setRdProxyKnown(false);
        mServer.secretStatus = 400;
        mServer.secretCode = "no_device";

        assertEquals(UtubotSettingsSync.Status.FAILED, mSync.syncOnce());
        assertTrue("the server answered: it gives this TV nothing", mSettings.isRdProxyKnown());
        assertFalse(UtubotRdProxy.current().isSet());
    }

    @Test
    public void aForeignNotFoundSaysNothingAboutTheSecrets() {
        mSettings.setRdProxyKnown(false);
        mServer.status = 404;

        assertEquals(UtubotSettingsSync.Status.OFF, mSync.syncOnce());
        assertFalse("only the backend's own code lifts it", mSettings.isRdProxyKnown());
        assertTrue(UtubotRdProxy.current().isSet());

        mServer.status = 0;

        assertEquals("asked again without a restart", UtubotSettingsSync.Status.SYNCED, mSync.syncOnce());
        assertTrue(mSettings.isRdProxyKnown());
    }

    @Test
    public void aTvWaitingForItsFirstServerAnswerSaysItWaitsAndNotThatTheProxyIsDown() {
        mSettings.setRdProxyKnown(false);
        assertTrue(UtubotSettings.isAwaitingServer());
        assertEquals(R.string.utubot_rd_proxy_waiting, UtubotFilmLog.blockedMessage());

        syncFirst();

        assertFalse(UtubotSettings.isAwaitingServer());
        assertEquals(R.string.utubot_rd_proxy_unreachable, UtubotFilmLog.blockedMessage());
    }

    @Test
    public void aTvNotPairedWithAServerIsNeverBlocked() {
        mSettings.setUrl("");
        mSettings.setToken("");
        mSettings.setRdProxyKnown(false);

        assertFalse(UtubotRdProxy.current().isSet());
        mSettings.setUrl("http://127.0.0.1:9");
        mSettings.setToken("t");
    }

    @Test
    public void whenTheServerStopsRequiringTheProxyTheTvGoesBackToDirect() {
        assignProxy("socks5://home.example:1080");
        syncFirst();
        assertTrue(UtubotRdProxy.current().isSet());

        mServer.secrets.clear();
        mServer.secrets.put("films_rd_proxy_required", "0");
        mServer.secretsRev = 10;
        mServer.version++;
        mSync.syncOnce();

        assertFalse(mSettings.isFilmsRdProxyRequired());
        assertFalse(UtubotRdProxy.current().isSet());
        assertEquals("", mSettings.getFilmsRdProxyUrl());
    }

    @Test
    public void anAppUpdateAsksForTheSecretsInFullEvenWhenTheRevisionDidNotMove() {
        mServer.secretsRev = 7;
        syncFirst();
        assertEquals(1, mServer.secretGets);
        mState.edit().remove("secrets_sig").commit(); // what an older app left behind

        assignProxy("http://home.example:3128");
        mServer.secretsRev = 7;
        mSync.syncOnce();

        assertEquals(2, mServer.secretGets);
        assertTrue(UtubotRdProxy.current().hasAddress());
    }

    @Test
    public void theTvReportsTheProxyStateWithoutTheAddressOrTheLogin() throws Exception {
        assignProxy("http://127.0.0.1:1");

        syncFirst();

        JSONObject report = null;

        for (JSONObject post : mServer.posts) {
            if (post.has("report")) {
                report = post.getJSONObject("report");
            }
        }

        assertNotNull(report);
        assertEquals("yes", report.getString("rd_proxy_required"));
        assertEquals("yes", report.getString("rd_proxy_applied"));
        assertEquals("failed", report.getString("rd_proxy_check"));
        String text = mServer.posts.toString();
        assertFalse(text.contains("127.0.0.1:1"));
        assertFalse(text.contains("rdhome"));
        assertFalse(text.contains("pw-CANARY-7731"));
        int sent = mServer.posts.size();
        mSync.syncOnce();
        assertEquals("unchanged: not sent again", sent, mServer.posts.size());
    }

    // ---- checkpoint 6: the user's secrets

    @Test
    public void aSecretOnTheServerReachesTheTvOnTheFirstSyncAndIsNotFetchedAgain() {
        mServer.secrets.put("films_rd_token", "rd-token-from-server");
        mServer.secrets.put("films_addon_url", "https://addon.example.org/key/manifest.json");
        mServer.secretsRev = 7;

        syncFirst();

        assertEquals("rd-token-from-server", mSettings.getFilmsRealDebridToken());
        assertEquals("https://addon.example.org/key/manifest.json", mSettings.getFilmsAddonUrl());
        assertTrue(mSync.secretOffers().isEmpty());
        assertEquals(1, mServer.secretGets);
        mSync.syncOnce();
        mSync.syncOnce();
        assertEquals("the revision did not move: no second fetch", 1, mServer.secretGets);
    }

    @Test
    public void aSecretRemovedOnTheWebIsRemovedFromTheTvButOnlyWhatTheServerGaveIt() {
        mServer.secrets.put("films_rd_token", "rd-token-from-server");
        mServer.secretsRev = 3;
        mSettings.setFilmsAddonUrl("https://typed.example.org/on/the/tv");
        syncFirst();
        mSync.answerSecretOffer("films_addon_url", false);

        mServer.secrets.clear();
        mServer.secretsRev = 4;
        mServer.version++;
        mSync.syncOnce();

        assertEquals("", mSettings.getFilmsRealDebridToken());
        assertEquals("what was typed on the TV stays", "https://typed.example.org/on/the/tv", mSettings.getFilmsAddonUrl());
    }

    @Test
    public void aTokenOnlyTheTvHasIsOfferedOnceAndNothingIsSentUntilTheOwnerAgrees() {
        mSettings.setFilmsRealDebridToken("rd-typed-on-the-tv");

        syncFirst();

        assertEquals(java.util.Arrays.asList("films_rd_token"), mSync.secretOffers());
        assertTrue("no silent upload", mServer.secretPuts.isEmpty());
        mSync.answerSecretOffer("films_rd_token", false);
        mServer.secretsRev = 1;
        mServer.version++;
        mSync.syncOnce();
        assertTrue("Not now is remembered", mSync.secretOffers().isEmpty());
        assertTrue(mServer.secretPuts.isEmpty());
        assertEquals("rd-typed-on-the-tv", mSettings.getFilmsRealDebridToken());
    }

    @Test
    public void whenTheOwnerAgreesTheTokenIsSentOnceWithTheNextRound() {
        mSettings.setFilmsRealDebridToken("rd-typed-on-the-tv");
        syncFirst();

        mSync.answerSecretOffer("films_rd_token", true);
        mSync.syncOnce();

        assertEquals(java.util.Arrays.asList("films_rd_token"), mServer.secretPuts);
        assertEquals("rd-typed-on-the-tv", mServer.secrets.get("films_rd_token"));
        assertTrue(mSync.secretOffers().isEmpty());
        mSync.syncOnce();
        assertEquals("sent once", 1, mServer.secretPuts.size());
    }

    @Test
    public void aServerWithoutSecretsOrWithoutAMasterKeyLeavesTheTvAsItWas() {
        mSettings.setFilmsRealDebridToken("rd-typed-on-the-tv");
        mServer.secretsRev = null;
        syncFirst();
        assertEquals(0, mServer.secretGets);

        mServer.secretsRev = 5;
        mServer.secretStatus = 503;
        mServer.secretCode = "secrets_not_set_up";
        mServer.version++;
        assertEquals(UtubotSettingsSync.Status.SYNCED, mSync.syncOnce());

        assertEquals("rd-typed-on-the-tv", mSettings.getFilmsRealDebridToken());
        assertTrue(mSync.secretOffers().isEmpty());
    }
}
