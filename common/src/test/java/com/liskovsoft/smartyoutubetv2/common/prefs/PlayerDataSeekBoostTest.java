package com.liskovsoft.smartyoutubetv2.common.prefs;

import org.junit.Test;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

/**
 * The temporary fast seek: the jump is the base times ten while it is on, and it expires when idle.
 */
public class PlayerDataSeekBoostTest {
    @Test
    public void effectiveJump_isTheBaseWhenOff() {
        assertEquals(10_000L, PlayerData.effectiveSeekJumpMs(10_000L, false));
        assertEquals(1_000L, PlayerData.effectiveSeekJumpMs(1_000L, false));
        assertEquals(60_000L, PlayerData.effectiveSeekJumpMs(60_000L, false));
    }

    @Test
    public void effectiveJump_isTenTimesTheBaseWhenOn() {
        assertEquals(100_000L, PlayerData.effectiveSeekJumpMs(10_000L, true));
        assertEquals(30_000L, PlayerData.effectiveSeekJumpMs(3_000L, true));
        assertEquals(600_000L, PlayerData.effectiveSeekJumpMs(60_000L, true));
    }

    @Test
    public void factor_isTen() {
        assertEquals(10, PlayerData.SEEK_BOOST_FACTOR);
    }

    @Test
    public void idleLimit_isTenMinutes() {
        assertEquals(600_000L, PlayerData.SEEK_BOOST_IDLE_MS);
    }

    @Test
    public void active_needsTheFlagAndARecentSeek() {
        long touched = 1_000_000;

        assertFalse(PlayerData.isSeekBoostActive(false, touched, touched));
        assertTrue(PlayerData.isSeekBoostActive(true, touched, touched));
        assertTrue(PlayerData.isSeekBoostActive(true, touched, touched + PlayerData.SEEK_BOOST_IDLE_MS));
    }

    @Test
    public void idle_expiresAfterTheLimit() {
        long touched = 1_000_000;

        assertFalse(PlayerData.isSeekBoostActive(true, touched, touched + PlayerData.SEEK_BOOST_IDLE_MS + 1));
    }

    @Test
    public void aZeroOrNegativeBaseIsReturnedAsIs() {
        assertEquals(0L, PlayerData.effectiveSeekJumpMs(0L, true));
        assertEquals(-5_000L, PlayerData.effectiveSeekJumpMs(-5_000L, true));
    }
}
