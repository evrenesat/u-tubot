package com.liskovsoft.smartyoutubetv2.common.utubot;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmSubtitles.Choice;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmSubtitles.External;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import java.nio.file.Files;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotFilmSubtitlesTest {
    @Test
    public void theBackendsListIsReadInItsOrderAndAnEntryWithoutAnIdIsDropped() throws Exception {
        String json = "{\"subtitles\":[{\"id\":\"a\",\"lang\":\"tur\",\"name\":\"x.srt\",\"score\":0.9,\"best\":true},{\"lang\":\"eng\"},"
                + "{\"id\":\"b\",\"lang\":\"eng\",\"name\":\"y.srt\",\"score\":0.5}]}";

        List<External> list = UtubotFilmSubtitles.parse(json);

        assertEquals(2, list.size());
        assertEquals("a", list.get(0).id);
        assertTrue(list.get(0).best);
        assertEquals("eng", list.get(1).lang);
        assertEquals(0, UtubotFilmSubtitles.parse("{}").size());
    }

    @Test
    public void theChoiceSurvivesStorageAndTheDelayIsBounded() {
        Choice choice = new Choice(Choice.EXTERNAL, "sub-1", "eng", 1_250);

        Choice back = Choice.decode(choice.encode());

        assertNotNull(back);
        assertEquals("external", back.kind);
        assertEquals("sub-1", back.id);
        assertEquals(1_250, back.delayMs);
        assertEquals(UtubotFilmSubtitles.DELAY_LIMIT_MS, new Choice(Choice.EXTERNAL, "x", "", 10 * UtubotFilmSubtitles.DELAY_LIMIT_MS).delayMs);
        assertNull(Choice.decode("nonsense"));
        assertNull(Choice.decode("external\tx\ten\tNaN"));
        assertNull(Choice.decode(null));
    }

    /** The sync rides on the choice through storage: withSync/withoutSync, and strings stored before the sync still read */
    @Test
    public void theSyncRidesOnTheChoiceThroughStorageAndOldStringsStillRead() {
        Choice synced = new Choice(Choice.EXTERNAL, "sub-1", "eng", 0).withSync(2_400, 1.008);

        Choice back = Choice.decode(synced.encode());

        assertNotNull(back);
        assertEquals(2_400, back.syncMs);
        assertEquals(1.008, back.syncScale, 0.0);
        assertTrue(back.hasSync());
        assertTrue(synced.withDelay(500).hasSync()); // the delay keeps the sync
        assertEquals(500, synced.withDelay(500).delayMs);
        assertFalse(synced.withoutSync().hasSync());
        assertEquals(0, synced.withoutSync().syncMs);
        assertEquals(1, synced.withoutSync().syncScale, 0.0);

        Choice old = Choice.decode("external\tsub-1\teng\t250"); // stored before this change: no sync

        assertNotNull(old);
        assertEquals(250, old.delayMs);
        assertEquals(0, old.syncMs);
        assertEquals(1, old.syncScale, 0.0);
        assertFalse(old.hasSync());
    }

    /** The file is the plain one of the subtitle: the delay and the sync are the renderer's timing map, not another file (b3) */
    @Test
    public void theFileIsThePlainOneWhateverTheDelayAndTheSync() {
        android.content.Context context = org.robolectric.RuntimeEnvironment.getApplication();
        Choice plain = new Choice(Choice.EXTERNAL, "sub-1", "eng", 0);
        Choice delayed = plain.withDelay(250);
        Choice synced = plain.withSync(2_400, 1.008);

        assertEquals(UtubotFilmSubtitles.file(context, "rel", plain), UtubotFilmSubtitles.file(context, "rel", delayed));
        assertEquals(UtubotFilmSubtitles.file(context, "rel", plain), UtubotFilmSubtitles.file(context, "rel", synced));
        assertEquals("sub-1.vtt", UtubotFilmSubtitles.file(context, "rel", plain).getName());
    }

    /** The retimed copies an earlier release left in the cache are deleted when found; the plain files stay */
    @Test
    public void theRetimedCopiesOfAnEarlierReleaseAreDeleted() throws Exception {
        java.io.File folder = Files.createTempDirectory("utubot-copies").toFile();
        java.io.File plain = write(folder, "sub-1.vtt");
        java.io.File delayed = write(folder, "sub-1.250.vtt");
        java.io.File synced = write(folder, "sub-1.sync2400@1.008.vtt");
        java.io.File other = write(folder, "sub-2.vtt");

        UtubotFilmSubtitles.deleteRetimedCopies(folder, "sub-1.vtt");

        assertTrue(plain.isFile());
        assertTrue(other.isFile()); // another subtitle of the release: its plain file is not a copy
        assertFalse(delayed.exists());
        assertFalse(synced.exists());
    }

    private static java.io.File write(java.io.File dir, String name) throws Exception {
        java.io.File file = new java.io.File(dir, name);
        Files.write(file.toPath(), "WEBVTT".getBytes(java.nio.charset.StandardCharsets.UTF_8));
        return file;
    }

    @Test
    public void aTitleHasItsOwnChoiceAndTheSeriesOneIsKeptApart() {
        android.content.Context context = org.robolectric.RuntimeEnvironment.getApplication();
        UtubotFilmSubtitles.Store store = new UtubotFilmSubtitles.Store(context);
        org.junit.Assert.assertNull(store.get("tt1:1:1"));

        store.set("tt1:1:1", new Choice(Choice.EXTERNAL, "n1", "tr", 1500));
        assertEquals("tr", store.get("tt1:1:1").lang);
        assertEquals(Choice.EXTERNAL, store.get("tt1:1:1").kind);
        assertEquals(1500, store.get("tt1:1:1").delayMs);
        org.junit.Assert.assertNull(store.get("tt1:1:2")); // the next episode has no choice of its own, so the series' and the account's apply
        org.junit.Assert.assertNull(store.get("tt1"));

        store.set("tt1", new Choice(Choice.OFF, "", "", 0));
        assertEquals(Choice.OFF, store.get("tt1").kind);
    }
}
