package com.liskovsoft.smartyoutubetv2.common.utubot.cache;

import org.junit.Test;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

/** The cache line of the player's controls: pushed on change only, at most every 5 s, never while the words stay the same */
public class FilmCacheStatusPushTest {

    @Test
    public void pausedWithStaticValuesMakesNoPushInFiveSimulatedSeconds() {
        FilmCacheStatusPush push = new FilmCacheStatusPush();
        int pushes = 0;

        if (push.push("Cached 39 % · 10.0 MB/s", 0)) {
            pushes++;
        }

        for (long ms = 1_000; ms <= 5_000; ms += 1_000) {
            if (push.push("Cached 39 % · 10.0 MB/s", ms)) {
                pushes++;
            }
        }

        assertEquals("one push, the first one", 1, pushes);
    }

    @Test
    public void changingWordsArePushedAtMostOncePerInterval() {
        FilmCacheStatusPush push = new FilmCacheStatusPush();
        assertTrue(push.push("Cached 39 % · 10.0 MB/s", 0));

        int pushes = 0;

        for (long ms = 1_000; ms < 10_000; ms += 1_000) {
            String text = "Cached 39 % · " + (ms % 2_000 == 0 ? "9.8" : "10.1") + " MB/s";

            if (push.push(text, ms)) {
                pushes++;
            }
        }

        assertEquals("the words change every second but the pushes are 5 s apart", 1, pushes);
    }

    @Test
    public void aHeldBackChangeIsPushedLaterAndTheShownTextIsNotMoved() {
        FilmCacheStatusPush push = new FilmCacheStatusPush();
        assertTrue(push.push("Cached 39 %", 0));
        assertFalse(push.push("Cached 40 %", 2_000));
        assertTrue("the change waits for the interval", push.push("Cached 40 %", 5_000));
        assertFalse(push.push("Cached 40 %", 6_000));
    }

    @Test
    public void aSourceChangeResetsTheShownText() {
        FilmCacheStatusPush push = new FilmCacheStatusPush();
        assertTrue(push.push("Cached 39 %", 0));
        push.reset();
        assertTrue("after a new source the first text goes through", push.push("Cached 39 %", 1_000));
    }

    @Test
    public void theFirstTextAlwaysGoesThrough() {
        assertTrue(new FilmCacheStatusPush().push("Cached 0 %", 0));
    }
}
