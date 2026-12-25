package com.liskovsoft.smartyoutubetv2.common.utubot;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmSubtitles.Choice;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmSubtitles.External;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotEquals;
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
    public void aDelayMovesEveryCueAndNeverBelowZero() {
        String vtt = "WEBVTT\n\n00:00:01.500 --> 00:00:03.250\nHello\n\n1:01:01.000 --> 1:01:02.000\nLate\n";

        String later = UtubotFilmSubtitles.shiftVtt(vtt, 2_000);
        String earlier = UtubotFilmSubtitles.shiftVtt(vtt, -2_000);

        assertTrue(later, later.contains("00:00:03.500 --> 00:00:05.250"));
        assertTrue(later, later.contains("01:01:03.000 --> 01:01:04.000"));
        assertTrue(earlier, earlier.contains("00:00:00.000 --> 00:00:01.250"));
        assertTrue(later.contains("Hello") && later.startsWith("WEBVTT"));
        assertEquals(vtt, UtubotFilmSubtitles.shiftVtt(vtt, 0));
    }

    /** The sync applies a scale and an offset to every cue time: new = scale * old + offset, never below zero */
    @Test
    public void aScaleAndOffsetRetimeEveryCueAndNeverBelowZero() {
        String vtt = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nHello\n\n00:00:10.000 --> 00:00:11.000\nLate\n";

        String scaled = UtubotFilmSubtitles.retimeVtt(vtt, 0, 2);
        assertTrue(scaled, scaled.contains("00:00:02.000 --> 00:00:04.000"));
        assertTrue(scaled, scaled.contains("00:00:20.000 --> 00:00:22.000"));

        String shifted = UtubotFilmSubtitles.retimeVtt(vtt, 2_400, 1);
        assertTrue(shifted, shifted.contains("00:00:03.400 --> 00:00:04.400"));

        String both = UtubotFilmSubtitles.retimeVtt(vtt, -500, 1.5);
        assertTrue(both, both.contains("00:00:01.000 --> 00:00:02.500")); // 1.5 s * 1.5 - 0.5 s = 1.0 s; 2 s * 1.5 - 0.5 s = 2.5 s

        String below = UtubotFilmSubtitles.retimeVtt(vtt, -60_000, 1);
        assertTrue(below, below.contains("00:00:00.000 --> 00:00:00.000"));

        assertEquals(vtt, UtubotFilmSubtitles.retimeVtt(vtt, 0, 1));
        assertEquals(UtubotFilmSubtitles.shiftVtt(vtt, 2_400), UtubotFilmSubtitles.retimeVtt(vtt, 2_400, 1));
    }

    @Test
    public void aLineOfTextWithATimeLikeNumberIsNotShifted() {
        String vtt = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nIt is 10:20:30.400 now\n";

        assertTrue(UtubotFilmSubtitles.shiftVtt(vtt, 1_000).contains("It is 10:20:30.400 now"));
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

    /** The synced copy and the plain copy are different files, named by the delay and the sync */
    @Test
    public void theFileIsNamedByDelayAndSync() {
        android.content.Context context = org.robolectric.RuntimeEnvironment.getApplication();
        Choice plain = new Choice(Choice.EXTERNAL, "sub-1", "eng", 0);
        Choice delayed = plain.withDelay(250);
        Choice synced = plain.withSync(2_400, 1.008);

        assertNotEquals(UtubotFilmSubtitles.file(context, "rel", plain), UtubotFilmSubtitles.file(context, "rel", delayed));
        assertNotEquals(UtubotFilmSubtitles.file(context, "rel", plain), UtubotFilmSubtitles.file(context, "rel", synced));
        assertNotEquals(UtubotFilmSubtitles.file(context, "rel", delayed), UtubotFilmSubtitles.file(context, "rel", synced));
        assertEquals(UtubotFilmSubtitles.file(context, "rel", plain), UtubotFilmSubtitles.file(context, "rel", "sub-1", 0));
        assertTrue(UtubotFilmSubtitles.file(context, "rel", synced).getName(), UtubotFilmSubtitles.file(context, "rel", synced).getName().contains("sync"));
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
