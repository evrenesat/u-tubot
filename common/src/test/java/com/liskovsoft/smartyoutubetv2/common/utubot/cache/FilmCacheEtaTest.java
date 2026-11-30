package com.liskovsoft.smartyoutubetv2.common.utubot.cache;

import org.junit.Test;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertTrue;

/** How long to wait: the cache must never run dry before the end of the film */
public class FilmCacheEtaTest {
    private static final long MB = 1024 * 1024;

    @Test
    public void aLinkFasterThanTheStreamNeedsNoWait() {
        // 4 GB film of 2 h = 0.57 MB/s ... a 10 MB/s link
        long remaining = 4000 * MB;
        double bitrate = remaining / 7200.0;

        assertEquals(0, FilmCacheEta.waitSeconds(remaining, 0, 10.0 * MB, bitrate));
    }

    @Test
    public void aSlowLinkWaitsForTheDifferenceOverTheWholeRest() {
        // 40 GB, 2 h: 5.69 MB/s; the link brings 4 MB/s (3.6 trusted)
        long remaining = 40_000 * MB;
        double bitrate = remaining / 7200.0;
        long wait = FilmCacheEta.waitSeconds(remaining, 0, 4.0 * MB, bitrate);
        double expected = remaining / (4.0 * MB * FilmCacheEta.SPEED_SAFETY) - 7200.0;

        assertEquals(Math.ceil(expected), wait, 0.5);
        assertTrue(wait > 3000);
    }

    @Test
    public void whatIsCachedShortensTheWait() {
        long remaining = 40_000 * MB;
        double bitrate = remaining / 7200.0;
        long none = FilmCacheEta.waitSeconds(remaining, 0, 4.0 * MB, bitrate);
        long some = FilmCacheEta.waitSeconds(remaining, 10_000 * MB, 4.0 * MB, bitrate);

        assertTrue(some < none);
        assertEquals((10_000 * MB) / (4.0 * MB * FilmCacheEta.SPEED_SAFETY), none - some, 1.5);
    }

    @Test
    public void everythingCachedIsSmooth() {
        assertEquals(0, FilmCacheEta.waitSeconds(100 * MB, 100 * MB, 0, 1.0 * MB));
        assertEquals(0, FilmCacheEta.waitSeconds(0, 0, 0, 0));
    }

    @Test
    public void withoutASpeedOrABitrateItIsUnknown() {
        assertEquals(FilmCacheEta.UNKNOWN, FilmCacheEta.waitSeconds(100 * MB, 0, 0, 1.0 * MB));
        assertEquals(FilmCacheEta.UNKNOWN, FilmCacheEta.waitSeconds(100 * MB, 0, 1.0 * MB, 0));
    }

    @Test
    public void minutesRoundUpAndAreAtLeastOne() {
        assertEquals(1, FilmCacheEta.minutes(1));
        assertEquals(1, FilmCacheEta.minutes(60));
        assertEquals(2, FilmCacheEta.minutes(61));
        assertEquals(10, FilmCacheEta.minutes(600));
    }

    @Test
    public void bitrateIsSizeOverLength() {
        assertEquals(1_000_000.0, FilmCacheEta.bitrate(2_000_000, 2_000), 0.001);
        assertEquals(0.0, FilmCacheEta.bitrate(0, 2_000), 0.0);
    }
}
