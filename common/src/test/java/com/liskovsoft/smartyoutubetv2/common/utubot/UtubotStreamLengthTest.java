package com.liskovsoft.smartyoutubetv2.common.utubot;

import org.junit.Test;

import static org.junit.Assert.assertEquals;

public class UtubotStreamLengthTest {
    private static final long CATALOGUE = 6_000_000;

    @Test
    public void theLengthThePlayerSawForThisReleaseWins() {
        assertEquals(5_700_000, UtubotStreamLength.resolve(5_700_000, "u", CATALOGUE, url -> 5_650_000));
    }

    @Test
    public void withoutOneTheFilesOwnHeaderIsRead() {
        assertEquals(5_650_000, UtubotStreamLength.resolve(0, "u", CATALOGUE, url -> 5_650_000));
    }

    @Test
    public void withoutEitherTheCatalogueRuntimeIsTheLastResort() {
        assertEquals(CATALOGUE, UtubotStreamLength.resolve(0, "u", CATALOGUE, url -> 0));
        assertEquals(0, UtubotStreamLength.resolve(0, "u", 0, null));
    }
}
