package com.liskovsoft.smartyoutubetv2.common.utubot.cache;

import org.junit.Test;

import static org.junit.Assert.assertEquals;

/** The share of reads answered by the cache */
public class FilmCacheTextTest {

    @Test
    public void noReadsYetReturnsMinusOne() {
        assertEquals(-1, FilmCacheText.hitPercent(0, 0));
    }

    @Test
    public void halfCachedIs50Percent() {
        assertEquals(75, FilmCacheText.hitPercent(75, 25));
    }

    @Test
    public void allCachedIs100Percent() {
        assertEquals(100, FilmCacheText.hitPercent(1, 0));
    }

    @Test
    public void noneCachedIs0Percent() {
        assertEquals(0, FilmCacheText.hitPercent(0, 5));
    }

    @Test
    public void negativeInputsCountAsZero() {
        assertEquals(0, FilmCacheText.hitPercent(-3, 5));
    }
}