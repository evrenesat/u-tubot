package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.view.KeyEvent;

import java.util.ArrayList;
import java.util.List;

/**
 * The last key events the remote key tester shows: name, code, down or up, repeat count and a long press mark
 */
public final class RemoteKeyLog {
    /** How long a key is held before it counts as a long press */
    public static final long LONG_PRESS_MS = 500;
    public static final int CAPACITY = 8;

    public static final class Entry {
        public final String name;
        public final int keyCode;
        private long mDownMs;
        private boolean mIsDown = true;
        private int mRepeatCount;
        private long mHeldMs;

        private Entry(String name, int keyCode, long downMs) {
            this.name = name;
            this.keyCode = keyCode;
            this.mDownMs = downMs;
        }

        public boolean isDown() {
            return mIsDown;
        }

        public int getRepeatCount() {
            return mRepeatCount;
        }

        /** The held time: up to now while the key is down, the whole press once it is up */
        public long heldMs(long nowMs) {
            return mIsDown ? Math.max(0, nowMs - mDownMs) : mHeldMs;
        }

        public boolean isLongPress(long nowMs) {
            return heldMs(nowMs) > LONG_PRESS_MS;
        }
    }

    private final List<Entry> mEntries = new ArrayList<>(); // newest first

    /**
     * @param action {@link KeyEvent#ACTION_DOWN} or {@link KeyEvent#ACTION_UP}; other actions are ignored
     * @param name the key's name, e.g. KEYCODE_PROG_YELLOW
     * @param timeMs the event time in milliseconds, the same clock for every event
     */
    public void record(int keyCode, String name, int action, int repeatCount, long timeMs) {
        record(keyCode, name, action, repeatCount, timeMs, timeMs);
    }

    /**
     * @param timeMs the event time of this event (KeyEvent.getEventTime), the clock of the held time
     * @param downTimeMs the time the key went down (KeyEvent.getDownTime): the held time is up to the release from here
     */
    public void record(int keyCode, String name, int action, int repeatCount, long timeMs, long downTimeMs) {
        if (action == KeyEvent.ACTION_DOWN) {
            Entry open = findOpen(keyCode);

            if (open != null && repeatCount > 0) {
                open.mRepeatCount = repeatCount;
                return;
            }

            if (open != null) {
                // A down without its up: close it where it stands
                close(open, timeMs);
            }

            mEntries.add(0, new Entry(name, keyCode, downTimeMs));

            while (mEntries.size() > CAPACITY) {
                mEntries.remove(mEntries.size() - 1);
            }
        } else if (action == KeyEvent.ACTION_UP) {
            // The up of a key whose down came before the tester opened (e.g. the OK that opened it) is not shown
            Entry open = findOpen(keyCode);

            if (open != null) {
                close(open, timeMs);
            }
        }
    }

    public List<Entry> entries() {
        return new ArrayList<>(mEntries);
    }

    public boolean isEmpty() {
        return mEntries.isEmpty();
    }

    private Entry findOpen(int keyCode) {
        for (Entry entry : mEntries) {
            if (entry.keyCode == keyCode && entry.mIsDown) {
                return entry;
            }
        }

        return null;
    }

    private static void close(Entry entry, long timeMs) {
        entry.mHeldMs = Math.max(0, timeMs - entry.mDownMs);
        entry.mIsDown = false;
    }

    /**
     * One line: "KEYCODE_BACK 4  down  repeat 0  long press", the long press mark only once the key is held over 500 ms
     */
    public static String format(Entry entry, long nowMs) {
        StringBuilder line = new StringBuilder();
        line.append(entry.name).append(' ').append(entry.keyCode);
        line.append(entry.isDown() ? "  down" : "  up");
        line.append("  repeat ").append(entry.getRepeatCount());

        if (entry.isLongPress(nowMs)) {
            line.append("  long press");
        }

        return line.toString();
    }
}
