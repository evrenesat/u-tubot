package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.view.KeyEvent;

import org.junit.Test;

import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

public class RemoteKeyLogTest {
    private static final String YELLOW = "KEYCODE_PROG_YELLOW";
    private static final String BACK = "KEYCODE_BACK";

    @Test
    public void aPressAndReleaseIsOneEntryWithItsHeldTime() {
        RemoteKeyLog log = new RemoteKeyLog();
        log.record(KeyEvent.KEYCODE_PROG_YELLOW, YELLOW, KeyEvent.ACTION_DOWN, 0, 1000);
        log.record(KeyEvent.KEYCODE_PROG_YELLOW, YELLOW, KeyEvent.ACTION_UP, 0, 1120);

        List<RemoteKeyLog.Entry> entries = log.entries();

        assertEquals(1, entries.size());
        assertEquals(KeyEvent.KEYCODE_PROG_YELLOW, entries.get(0).keyCode);
        assertFalse(entries.get(0).isDown());
        assertEquals(120, entries.get(0).heldMs(5000));
        assertFalse(entries.get(0).isLongPress(5000));
    }

    @Test
    public void newestEventsComeFirstAndOnlyEightAreKept() {
        RemoteKeyLog log = new RemoteKeyLog();

        for (int i = 0; i < 10; i++) {
            log.record(100 + i, "KEY_" + i, KeyEvent.ACTION_DOWN, 0, i * 10L);
            log.record(100 + i, "KEY_" + i, KeyEvent.ACTION_UP, 0, i * 10L + 5);
        }

        List<RemoteKeyLog.Entry> entries = log.entries();

        assertEquals(RemoteKeyLog.CAPACITY, entries.size());
        assertEquals("KEY_9", entries.get(0).name);
        assertEquals("KEY_2", entries.get(7).name);
    }

    @Test
    public void repeatsRaiseTheCountWithoutANewEntry() {
        RemoteKeyLog log = new RemoteKeyLog();
        log.record(KeyEvent.KEYCODE_BACK, BACK, KeyEvent.ACTION_DOWN, 0, 0);
        log.record(KeyEvent.KEYCODE_BACK, BACK, KeyEvent.ACTION_DOWN, 1, 300);
        log.record(KeyEvent.KEYCODE_BACK, BACK, KeyEvent.ACTION_DOWN, 2, 400);
        log.record(KeyEvent.KEYCODE_BACK, BACK, KeyEvent.ACTION_UP, 0, 450);

        List<RemoteKeyLog.Entry> entries = log.entries();

        assertEquals(1, entries.size());
        assertEquals(2, entries.get(0).getRepeatCount());
        assertEquals(450, entries.get(0).heldMs(9999));
    }

    @Test
    public void aKeyHeldOver500MsIsALongPress() {
        RemoteKeyLog log = new RemoteKeyLog();
        log.record(KeyEvent.KEYCODE_PROG_YELLOW, YELLOW, KeyEvent.ACTION_DOWN, 0, 0);

        assertFalse(log.entries().get(0).isLongPress(500));
        assertTrue(log.entries().get(0).isLongPress(501));

        log.record(KeyEvent.KEYCODE_PROG_YELLOW, YELLOW, KeyEvent.ACTION_UP, 0, 700);
        assertTrue(log.entries().get(0).isLongPress(5000));
    }

    @Test
    public void theLongPressMarkFollowsTheThresholdTheTesterSets() {
        RemoteKeyLog log = new RemoteKeyLog();
        log.setLongPressMs(400); // the platform's long press timeout
        assertEquals(400, log.getLongPressMs());
        log.record(KeyEvent.KEYCODE_PROG_YELLOW, YELLOW, KeyEvent.ACTION_DOWN, 0, 0);

        assertFalse(log.entries().get(0).isLongPress(399));
        assertTrue(log.entries().get(0).isLongPress(450));

        log.setLongPressMs(0);
        assertEquals(RemoteKeyLog.LONG_PRESS_MS, log.getLongPressMs());
        assertFalse(log.entries().get(0).isLongPress(450));
    }

    @Test
    public void backHeldOneSecondIsSeenAsALongPress() {
        RemoteKeyLog log = new RemoteKeyLog();
        log.record(KeyEvent.KEYCODE_BACK, BACK, KeyEvent.ACTION_DOWN, 0, 0);
        log.record(KeyEvent.KEYCODE_BACK, BACK, KeyEvent.ACTION_DOWN, 1, 500);
        log.record(KeyEvent.KEYCODE_BACK, BACK, KeyEvent.ACTION_UP, 0, 1000);

        assertTrue(log.entries().get(0).isLongPress(1000));
    }

    @Test
    public void anUpWithoutItsDownIsNotShown() {
        RemoteKeyLog log = new RemoteKeyLog();
        log.record(KeyEvent.KEYCODE_DPAD_CENTER, "KEYCODE_DPAD_CENTER", KeyEvent.ACTION_UP, 0, 50);

        assertTrue(log.isEmpty());
    }

    @Test
    public void formatShowsNameCodeStateRepeatAndTheLongPressMark() {
        RemoteKeyLog log = new RemoteKeyLog();
        log.record(KeyEvent.KEYCODE_PROG_YELLOW, YELLOW, KeyEvent.ACTION_DOWN, 0, 0);
        assertEquals("KEYCODE_PROG_YELLOW 185  down  repeat 0", RemoteKeyLog.format(log.entries().get(0), 100));
        assertEquals("KEYCODE_PROG_YELLOW 185  down  repeat 0  long press", RemoteKeyLog.format(log.entries().get(0), 900));

        log.record(KeyEvent.KEYCODE_PROG_YELLOW, YELLOW, KeyEvent.ACTION_UP, 0, 900);
        assertEquals("KEYCODE_PROG_YELLOW 185  up  repeat 0  long press", RemoteKeyLog.format(log.entries().get(0), 2000));
    }

    @Test
    public void aDownWithoutAnUpIsClosedWhenTheSameKeyComesAgain() {
        RemoteKeyLog log = new RemoteKeyLog();
        log.record(KeyEvent.KEYCODE_PROG_YELLOW, YELLOW, KeyEvent.ACTION_DOWN, 0, 0);
        log.record(KeyEvent.KEYCODE_PROG_YELLOW, YELLOW, KeyEvent.ACTION_DOWN, 0, 2000);

        List<RemoteKeyLog.Entry> entries = log.entries();

        assertEquals(2, entries.size());
        assertFalse(entries.get(1).isDown());
        assertEquals(2000, entries.get(1).heldMs(9999));
    }

    @Test
    public void theHeldTimeIsMeasuredOnTheEventClockNotTheDispatchClock() {
        RemoteKeyLog log = new RemoteKeyLog();
        log.record(KeyEvent.KEYCODE_PROG_YELLOW, YELLOW, KeyEvent.ACTION_DOWN, 0, 1000, 1000);
        log.record(KeyEvent.KEYCODE_PROG_YELLOW, YELLOW, KeyEvent.ACTION_UP, 0, 1040, 1000);

        assertEquals(40, log.entries().get(0).heldMs(9999));
        assertFalse(log.entries().get(0).isLongPress(9999));
    }

    @Test
    public void aQuickTapQueuedBehindARedrawIsNotALongPress() {
        RemoteKeyLog log = new RemoteKeyLog();
        log.record(KeyEvent.KEYCODE_PROG_YELLOW, YELLOW, KeyEvent.ACTION_DOWN, 0, 1000, 1000);
        log.record(KeyEvent.KEYCODE_PROG_YELLOW, YELLOW, KeyEvent.ACTION_UP, 0, 1080, 1000);

        assertFalse(log.entries().get(0).isLongPress(90_000));
    }
}
