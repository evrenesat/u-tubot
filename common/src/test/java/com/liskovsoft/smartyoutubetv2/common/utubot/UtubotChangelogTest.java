package com.liskovsoft.smartyoutubetv2.common.utubot;

import com.liskovsoft.smartyoutubetv2.common.misc.GitHubReleases;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotChangelog.Entry;

import android.os.Looper;

import org.json.JSONException;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import java.util.List;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicReference;
import java.util.TimeZone;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotChangelogTest {
    private static final TimeZone UTC = TimeZone.getTimeZone("UTC");
    private static final String ANSWER = "{\"kind\":\"backend\",\"current\":\"0.3.9+abc\",\"entries\":["
            + "{\"kind\":\"backend\",\"version\":\"0.3.9+abc\",\"at\":1795600800.0,\"commit\":\"abc\",\"changes\":["
            + "{\"group\":\"fixes\",\"text\":\"Cuts: skip works\",\"pr\":4},"
            + "{\"group\":\"features\",\"text\":\"Captions: faster\",\"pr\":null},"
            + "{\"group\":\"other\",\"text\":\"Tidy\"},{\"group\":\"fixes\",\"text\":\"  \"}]},"
            + "{\"version\":\"\"},{\"version\":\"0.3.8+old\",\"at\":0,\"changes\":[]}]}";

    @Test
    public void parse_keepsTheOrderAndDropsEmptyRows() throws JSONException {
        List<Entry> entries = UtubotChangelog.parse(ANSWER);

        assertEquals(2, entries.size());
        assertEquals("0.3.9+abc", entries.get(0).version);
        assertEquals(1795600800000L, entries.get(0).atMs);
        assertEquals(3, entries.get(0).changes.size());
        assertEquals("0.3.8+old", entries.get(1).version);
    }

    @Test
    public void text_groupsNewFixedOther() throws JSONException {
        Entry entry = UtubotChangelog.parse(ANSWER).get(0);

        assertEquals("2026-11-25 10:00\n\nNew\n- Captions: faster\n\nFixed\n- Cuts: skip works\n\nChanged\n- Tidy",
                UtubotChangelog.text(entry, UTC, "none"));
    }

    @Test
    public void text_saysWhenNothingWasListed() throws JSONException {
        Entry entry = UtubotChangelog.parse(ANSWER).get(1);

        assertEquals("No visible changes", UtubotChangelog.text(entry, UTC, "No visible changes"));
    }

    @Test
    public void title_hasTheVersionAndTime() throws JSONException {
        List<Entry> entries = UtubotChangelog.parse(ANSWER);

        assertEquals("Backend 0.3.9+abc - 2026-11-25 10:00", UtubotChangelog.title("Backend", entries.get(0), UTC));
        assertEquals("Backend 0.3.8+old", UtubotChangelog.title("Backend", entries.get(1), UTC));
    }

    @Test
    public void find_matchesTheInstalledVersion() throws JSONException {
        List<Entry> entries = UtubotChangelog.parse(ANSWER);

        assertNotNull(UtubotChangelog.find(entries, "0.3.8+old"));
        assertNull(UtubotChangelog.find(entries, "0.3.7"));
    }

    private static final String APP_ANSWER = "{\"kind\":\"app\",\"entries\":["
            + entry("0.3.241", "[{\"group\":\"fixes\",\"text\":\"Fixed: Cuts no longer skip the wrong scene\"}]")
            + "," + entry("0.3.240", "[]")
            + "," + entry("0.3.239", "[]")
            + "," + entry("0.3.230", "[{\"group\":\"features\",\"text\":\"New: A Stand button on the phone\"},"
            + "{\"group\":\"fixes\",\"text\":\"Fixed: Cuts no longer skip the wrong scene\"}]")
            + "," + entry("0.3.220", "[{\"group\":\"other\",\"text\":\"Changed: Subtitles are shown in sentence case\"},"
            + "{\"group\":\"features\",\"text\":\"New: A Fast seek x10 button in the player\"}]")
            + "," + entry("0.3.200", "[{\"group\":\"fixes\",\"text\":\"Fixed: Already seen\"}]")
            + "]}";

    private static String entry(String version, String changes) {
        return "{\"kind\":\"app\",\"version\":\"" + version + "\",\"at\":1795600800.0,\"commit\":\"\",\"changes\":" + changes + "}";
    }

    @Test
    public void whatsNewPage_isOneReleaseWithEveryVersion() throws JSONException {
        UtubotWhatsNewPage page = UtubotWhatsNewPage.build(UtubotChangelog.parse(APP_ANSWER), null, "0.3.230", null,
                UTC, new UtubotWhatsNewPage.Labels("Installed now", "Not installed yet", "Update to %s",
                        "Server updates", "No visible changes", "No notes for this version yet"));

        GitHubReleases.Release release = UtubotWhatsNew.pageRelease("What's new", page);

        assertEquals("What's new", release.version);
        assertEquals(0, release.publishedMs);
        assertTrue(release.bodyHtml.contains("0.3.241"));
        assertTrue(release.bodyHtml.contains("0.3.230"));
        assertTrue(release.bodyHtml.contains("0.3.220"));
        assertTrue(release.bodyHtml.contains("0.3.200"));
        assertTrue(release.bodyHtml.contains("utubot-update:now"));
    }

    @Test
    public void textSince_listsEveryVersionInBetweenGroupedWithoutLabelsAndDuplicates() throws JSONException {
        String text = UtubotChangelog.textSince(UtubotChangelog.parse(APP_ANSWER), "0.3.200", "0.3.241", "Changes since 0.3.200");

        assertEquals("Changes since 0.3.200\n\n"
                + "New\n- A Stand button on the phone\n- A Fast seek x10 button in the player\n\n"
                + "Fixed\n- Cuts no longer skip the wrong scene\n\n"
                + "Changed\n- Subtitles are shown in sentence case", text);
    }

    @Test
    public void textSince_isNullWhenNothingIsVisibleToTheOwner() throws JSONException {
        // 0.3.239 had no line for the owner: the pop-up of that update must not appear
        List<Entry> entries = UtubotChangelog.parse(APP_ANSWER);

        assertNull(UtubotChangelog.textSince(entries, "0.3.238", "0.3.239", "x"));
        assertNull(UtubotChangelog.textSince(entries, "0.3.238", "0.3.240", "x"));
        assertNull(UtubotChangelog.textSince(entries, "0.3.241", "0.3.241", "x"));
        assertNull(UtubotChangelog.textSince(entries, "0.3.300", "0.3.250", "x"));
        assertNull(UtubotChangelog.textSince(UtubotChangelog.parse("{\"entries\":[]}"), "0.3.1", "0.3.2", "x"));
    }

    @Test
    public void textSince_dropsTheBackendFillerLines() throws JSONException {
        List<Entry> entries = UtubotChangelog.parse("{\"entries\":[" + entry("0.3.5", "[{\"group\":\"other\",\"text\":\"Maintenance only\"},"
                + "{\"group\":\"other\",\"text\":\"+ 3 smaller fixes\"}]") + "]}");

        assertNull(UtubotChangelog.textSince(entries, "0.3.4", "0.3.5", "x"));
        assertEquals("2026-11-25 10:00\n\nNo visible changes", UtubotChangelog.text(entries.get(0), UTC, "No visible changes"));
    }

    @Test
    public void compareVersions_isNumeric() {
        assertTrue(UtubotChangelog.compareVersions("0.3.10", "0.3.9") > 0);
        assertTrue(UtubotChangelog.compareVersions("0.3.9", "0.3.10") < 0);
        assertEquals(0, UtubotChangelog.compareVersions("0.3.9", "0.3.9"));
        assertTrue(UtubotChangelog.compareVersions("0.4.0", "0.3.241") > 0);
    }

    @Test
    public void isPending_onlyAfterAnUpdate() {
        assertFalse(UtubotWhatsNew.isPending("", "0.3.5"));
        assertFalse(UtubotWhatsNew.isPending("0.3.5", "0.3.5"));
        assertFalse(UtubotWhatsNew.isPending("0.3.5", ""));
        assertTrue(UtubotWhatsNew.isPending("0.3.4", "0.3.5"));
    }

    @Test
    public void isRecordable_onlyWhenTheServerHistoryHasTheVersion() throws JSONException {
        // While the server has no entry for the installed version (the sync lags the release) the notes are
        // offered again at the next check: the version must not be recorded as seen yet
        List<Entry> entries = UtubotChangelog.parse(APP_ANSWER);

        assertTrue(UtubotWhatsNew.isRecordable(entries, "0.3.241", 1));
        assertFalse(UtubotWhatsNew.isRecordable(entries, "0.3.242", 1));
        assertFalse(UtubotWhatsNew.isRecordable(null, "0.3.241", 1));
        assertFalse(UtubotWhatsNew.isRecordable(entries, null, 1));
    }

    @Test
    public void isRecordable_afterTheOffersAreUsedUp() {
        // A build the server never learns of (a sideloaded prerelease) must not hold the update check for good:
        // after MAX_OFFERS offers the version is recorded as seen even without an entry
        assertFalse(UtubotWhatsNew.isRecordable(null, "0.3.242", UtubotWhatsNew.MAX_OFFERS - 1));
        assertTrue(UtubotWhatsNew.isRecordable(null, "0.3.242", UtubotWhatsNew.MAX_OFFERS));
        assertTrue(UtubotWhatsNew.isRecordable(null, "0.3.242", UtubotWhatsNew.MAX_OFFERS + 1));
    }

    @Test
    public void offersFor_countsOnlyTheInstalledVersion() {
        assertEquals(2, UtubotWhatsNew.offersFor("0.3.242", 2, "0.3.242"));
        // A further update starts counting anew: the stored count belongs to the version before it
        assertEquals(0, UtubotWhatsNew.offersFor("0.3.241", 2, "0.3.242"));
        assertEquals(0, UtubotWhatsNew.offersFor("", 0, "0.3.242"));
        assertEquals(0, UtubotWhatsNew.offersFor("0.3.242", 2, null));
    }

    @Test
    public void observeBoth_readsBothKindsOffTheMainThread() throws InterruptedException {
        // What's new failed on the TV with NetworkOnMainThreadException: the request ran on the subscribing (main) thread
        AtomicReference<Thread> requestThread = new AtomicReference<>();
        AtomicReference<String> kinds = new AtomicReference<>("");
        CountDownLatch asked = new CountDownLatch(2);

        UtubotChangelog.observeBoth(kind -> {
            requestThread.set(Thread.currentThread());
            kinds.set(kinds.get() + kind + ";");
            asked.countDown();

            return ANSWER;
        }).subscribe(both -> { }, error -> { });

        assertTrue(asked.await(5, TimeUnit.SECONDS));
        assertEquals("app;backend;", kinds.get());
        assertNotNull(requestThread.get());
        assertFalse(requestThread.get() == Looper.getMainLooper().getThread());
    }
}
