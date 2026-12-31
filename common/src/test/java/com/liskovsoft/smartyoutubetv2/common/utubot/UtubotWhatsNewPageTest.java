package com.liskovsoft.smartyoutubetv2.common.utubot;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotChangelog.Entry;

import org.json.JSONException;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.TimeZone;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotWhatsNewPageTest {
    private static final TimeZone UTC = TimeZone.getTimeZone("UTC");
    private static final long AT = 1795600800000L;
    private static final UtubotWhatsNewPage.Labels LABELS = new UtubotWhatsNewPage.Labels(
            "Installed now", "Not installed yet", "Update to %s", "Server updates",
            "No visible changes", "No notes for this version yet");

    private static Entry entry(String version, String group, String text) {
        return new Entry(version, AT, Collections.singletonList(new String[]{group, text}));
    }

    private static Entry entry(String version, String... pairs) {
        List<String[]> changes = new ArrayList<>();
        for (int i = 0; i + 1 < pairs.length; i += 2) {
            changes.add(new String[]{pairs[i], pairs[i + 1]});
        }
        return new Entry(version, AT, changes);
    }

    private static String headingLine(String text, String version) {
        for (String line : text.split("\n")) {
            if (line.startsWith(version + " ")) {
                return line;
            }
        }
        return null;
    }

    @Test
    public void page_listsInstalledSkippedAndNewerVersionsOnOnePage() {
        List<Entry> app = new ArrayList<>();
        app.add(entry("0.3.242", "features", "New: Four"));
        app.add(entry("0.3.241", "features", "New: Three"));
        app.add(entry("0.3.240", "features", "New: Two"));
        app.add(entry("0.3.239", "features", "New: One"));

        UtubotWhatsNewPage page = UtubotWhatsNewPage.build(app, Collections.emptyList(), "0.3.240", "", UTC, LABELS);

        assertEquals(4, page.versions);
        String text = page.text;
        assertTrue(text.indexOf("0.3.242") < text.indexOf("0.3.241"));
        assertTrue(text.indexOf("0.3.241") < text.indexOf("0.3.240"));
        assertTrue(text.indexOf("0.3.240") < text.indexOf("0.3.239"));
        assertTrue(headingLine(text, "0.3.242").endsWith("Not installed yet"));
        assertTrue(headingLine(text, "0.3.241").endsWith("Not installed yet"));
        assertTrue(headingLine(text, "0.3.240").endsWith("Installed now"));
        assertEquals("0.3.239 · 2026-11-25 10:00", headingLine(text, "0.3.239"));
    }

    @Test
    public void page_sortsOldestFirstEntriesNewestFirstAndVersionsNumerically() {
        List<Entry> app = new ArrayList<>();
        app.add(entry("0.3.9", "features", "New: Nine"));
        app.add(entry("0.3.10", "features", "New: Ten"));
        app.add(entry("0.3.2", "features", "New: Two"));

        UtubotWhatsNewPage page = UtubotWhatsNewPage.build(app, Collections.emptyList(), "", "", UTC, LABELS);

        assertTrue(page.text.indexOf("0.3.10") < page.text.indexOf("0.3.9"));
        assertTrue(page.text.indexOf("0.3.9") < page.text.indexOf("0.3.2"));
    }

    @Test
    public void page_leavesOutVersionsWithNoVisibleLineButShowsInstalledWithNoVisibleChanges() {
        List<Entry> app = new ArrayList<>();
        app.add(entry("0.3.242", "other", "Maintenance only"));
        app.add(entry("0.3.241", "features", "New: Three"));
        app.add(new Entry("0.3.240", AT, Collections.emptyList()));

        UtubotWhatsNewPage page = UtubotWhatsNewPage.build(app, Collections.emptyList(), "0.3.240", "", UTC, LABELS);

        assertEquals(2, page.versions);
        assertFalse(page.text.contains("0.3.242"));
        assertTrue(page.text.contains("0.3.240"));
        assertTrue(page.text.contains("No visible changes"));
        assertTrue(page.html.contains("No visible changes"));
    }

    @Test
    public void page_insertsMissingInstalledVersionAtItsPlaceWithNoNotes() {
        List<Entry> app = new ArrayList<>();
        app.add(entry("0.3.242", "features", "New: Four"));
        app.add(entry("0.3.238", "features", "New: One"));

        UtubotWhatsNewPage page = UtubotWhatsNewPage.build(app, Collections.emptyList(), "0.3.240", "", UTC, LABELS);

        assertEquals(3, page.versions);
        assertTrue(page.text.indexOf("0.3.242") < page.text.indexOf("0.3.240"));
        assertTrue(page.text.indexOf("0.3.240") < page.text.indexOf("0.3.238"));
        assertEquals("0.3.240 · Installed now", headingLine(page.text, "0.3.240"));
        assertTrue(page.text.contains("No notes for this version yet"));
        assertTrue(page.html.contains("No notes for this version yet"));
    }

    @Test
    public void page_updateLabelComesFromNewerOrNewestNewerShownOrIsEmptyAndLinkOnlyWithLabel() {
        List<Entry> app = new ArrayList<>();
        app.add(entry("0.3.242", "features", "New: Four"));
        app.add(entry("0.3.241", "features", "New: Three"));

        UtubotWhatsNewPage fromNewer = UtubotWhatsNewPage.build(app, Collections.emptyList(), "0.3.240", "0.3.250", UTC, LABELS);
        assertEquals("Update to 0.3.250", fromNewer.updateLabel);
        assertTrue(fromNewer.html.contains("href=\"utubot-update:now\""));
        assertTrue(fromNewer.html.contains("Update to 0.3.250"));

        UtubotWhatsNewPage fromNewestShown = UtubotWhatsNewPage.build(app, Collections.emptyList(), "0.3.240", "", UTC, LABELS);
        assertEquals("Update to 0.3.242", fromNewestShown.updateLabel);
        assertTrue(fromNewestShown.html.contains("href=\"utubot-update:now\""));

        List<Entry> older = Collections.singletonList(entry("0.3.239", "features", "New: One"));
        UtubotWhatsNewPage nothingNewer = UtubotWhatsNewPage.build(older, Collections.emptyList(), "0.3.240", "", UTC, LABELS);
        assertEquals("", nothingNewer.updateLabel);
        assertFalse(nothingNewer.html.contains("utubot-update:now"));
    }

    @Test
    public void page_headingShowsTimeInGivenZone() {
        List<Entry> app = Collections.singletonList(entry("0.3.242", "features", "New: Four"));

        UtubotWhatsNewPage utc = UtubotWhatsNewPage.build(app, Collections.emptyList(), "0.3.240", "", UTC, LABELS);
        UtubotWhatsNewPage amsterdam = UtubotWhatsNewPage.build(app, Collections.emptyList(), "0.3.240", "",
                TimeZone.getTimeZone("Europe/Amsterdam"), LABELS);

        assertTrue(headingLine(utc.text, "0.3.242").contains("2026-11-25 10:00"));
        assertTrue(headingLine(amsterdam.text, "0.3.242").contains("2026-11-25 11:00"));
        assertFalse(headingLine(utc.text, "0.3.242").contains("2026-11-25 11:00"));
    }

    @Test
    public void page_putsServerDeploysAfterAppVersionsUnderServerUpdatesAndOmitsWhenNoneVisible() {
        List<Entry> app = Collections.singletonList(entry("0.3.242", "features", "New: Four"));
        List<Entry> backend = new ArrayList<>();
        backend.add(entry("0.3.9+abc", "features", "New: Faster"));
        backend.add(new Entry("0.3.8+old", 0, Collections.emptyList()));

        UtubotWhatsNewPage page = UtubotWhatsNewPage.build(app, backend, "", "", UTC, LABELS);

        assertEquals(2, page.versions);
        int appAt = page.text.indexOf("0.3.242");
        int serverAt = page.text.indexOf("Server updates");
        int deployAt = page.text.indexOf("0.3.9+abc");
        assertTrue(appAt < serverAt);
        assertTrue(serverAt < deployAt);
        assertFalse(page.text.contains("0.3.8+old"));
        assertTrue(page.html.contains("<h2>Server updates</h2>"));

        List<Entry> noVisible = Collections.singletonList(new Entry("0.3.8+old", AT, Collections.emptyList()));
        UtubotWhatsNewPage withoutServer = UtubotWhatsNewPage.build(app, noVisible, "", "", UTC, LABELS);
        assertEquals(1, withoutServer.versions);
        assertFalse(withoutServer.text.contains("Server updates"));
        assertFalse(withoutServer.html.contains("Server updates"));
    }

    @Test
    public void page_encodesHtmlButKeepsText() {
        List<Entry> app = Collections.singletonList(entry("0.3.242", "features", "New: A <tag> & more"));

        UtubotWhatsNewPage page = UtubotWhatsNewPage.build(app, Collections.emptyList(), "", "", UTC, LABELS);

        assertTrue(page.text.contains("A <tag> & more"));
        assertTrue(page.html.contains("A &lt;tag&gt; &amp; more"));
        assertFalse(page.html.contains("<tag>"));
    }

    @Test
    public void page_isEmptyWhenBothListsAreEmpty() {
        UtubotWhatsNewPage page = UtubotWhatsNewPage.build(Collections.emptyList(), Collections.emptyList(), "", "", UTC, LABELS);

        assertEquals(0, page.versions);
        assertEquals("", page.html);
        assertEquals("", page.text);
        assertEquals("", page.updateLabel);
    }

    private static final String ANSWER = "{\"kind\":\"backend\",\"current\":\"0.3.9+abc\",\"entries\":["
            + "{\"kind\":\"backend\",\"version\":\"0.3.9+abc\",\"at\":1795600800.0,\"commit\":\"abc\",\"changes\":["
            + "{\"group\":\"fixes\",\"text\":\"Cuts: skip works\",\"pr\":4},"
            + "{\"group\":\"features\",\"text\":\"Captions: faster\",\"pr\":null},"
            + "{\"group\":\"other\",\"text\":\"Tidy\"},{\"group\":\"fixes\",\"text\":\"  \"}]},"
            + "{\"version\":\"\"},{\"version\":\"0.3.8+old\",\"at\":0,\"changes\":[]}]}";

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
    public void page_keepsEveryLineTheRowsShowToday() throws JSONException {
        List<Entry> appEntries = UtubotChangelog.parse(APP_ANSWER);
        List<Entry> backendEntries = UtubotChangelog.parse(ANSWER);
        UtubotWhatsNewPage page = UtubotWhatsNewPage.build(appEntries, backendEntries, "0.3.240", "", UTC, LABELS);

        for (Entry entry : appEntries) {
            assertEntryLinesAndHeading(entry, page);
        }
        for (Entry entry : backendEntries) {
            assertEntryLinesAndHeading(entry, page);
        }
    }

    private static void assertEntryLinesAndHeading(Entry entry, UtubotWhatsNewPage page) {
        List<String[]> visible = UtubotChangelog.visibleLines(entry);
        String oldText = UtubotChangelog.text(entry, UTC, "none");

        for (String raw : oldText.split("\n")) {
            if (!raw.startsWith("- ")) {
                continue;
            }
            String line = raw.substring(2);
            boolean found = false;
            for (String[] pair : visible) {
                if (pair[1].equals(line)) {
                    assertTrue(page.text.contains(pair[0] + ": " + line));
                    found = true;
                }
            }
            assertTrue("line not behind its word: " + line, found);
        }

        if (!visible.isEmpty()) {
            assertTrue("version heading missing: " + entry.version, page.text.contains(entry.version + " · "));
        }
    }
}
