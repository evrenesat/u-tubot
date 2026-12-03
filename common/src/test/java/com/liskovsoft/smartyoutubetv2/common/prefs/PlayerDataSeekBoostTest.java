package com.liskovsoft.smartyoutubetv2.common.prefs;

import org.junit.Test;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

/**
 * The temporary fast seek: the jump is the seek step times ten while it is on, and it expires when idle.
 */
public class PlayerDataSeekBoostTest {
    @Test
    public void effectiveJump_isTheStepWhenOff() {
        assertEquals(10_000, PlayerData.effectiveSeekJumpMs(10_000, false));
        assertEquals(1_000, PlayerData.effectiveSeekJumpMs(1_000, false));
        assertEquals(60_000, PlayerData.effectiveSeekJumpMs(60_000, false));
    }

    @Test
    public void effectiveJump_isTenTimesTheStepWhenOn() {
        assertEquals(100_000, PlayerData.effectiveSeekJumpMs(10_000, true));
        assertEquals(10_000, PlayerData.effectiveSeekJumpMs(1_000, true));
        assertEquals(30_000, PlayerData.effectiveSeekJumpMs(3_000, true));
        assertEquals(600_000, PlayerData.effectiveSeekJumpMs(60_000, true));
    }

    @Test
    public void factor_isTen() {
        assertEquals(10, PlayerData.SEEK_BOOST_FACTOR);
    }

    @Test
    public void idleLimit_isTenMinutes() {
        assertEquals(600_000, PlayerData.SEEK_BOOST_IDLE_MS);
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
}
