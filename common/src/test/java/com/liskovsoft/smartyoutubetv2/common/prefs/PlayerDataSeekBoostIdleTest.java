package com.liskovsoft.smartyoutubetv2.common.prefs;

import com.liskovsoft.smartyoutubetv2.common.utils.Utils;

import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import java.lang.reflect.Field;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

/**
 * The fast seek lives on the seeks: a jump (the remote's forward and rewind, the d-pad progress seek) refreshes its idle limit, ten
 * minutes without one ends it.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class PlayerDataSeekBoostIdleTest {
    @Before
    public void setUp() {
        getData().clearSeekBoost();
    }

    @After
    public void tearDown() {
        getData().clearSeekBoost();
        Utils.sHandler.removeCallbacksAndMessages(null);
    }

    @Test
    public void aJump_keepsTheFastSeekOnPastTheIdleLimit() throws Exception {
        PlayerData data = getData();
        data.setSeekBoostEnabled(true);
        ageTheTouch(data, PlayerData.SEEK_BOOST_IDLE_MS - 1_000);

        assertEquals(100_000L, data.boostedJumpMs(10_000L)); // a press: it refreshes the limit
        ageTheTouch(data, PlayerData.SEEK_BOOST_IDLE_MS - 1_000);

        assertTrue(data.isSeekBoostEnabled());
    }

    @Test
    public void withoutAJump_theFastSeekExpires() throws Exception {
        PlayerData data = getData();
        data.setSeekBoostEnabled(true);
        ageTheTouch(data, PlayerData.SEEK_BOOST_IDLE_MS + 1);

        assertFalse(data.isSeekBoostEnabled());
        assertEquals(10_000L, data.boostedJumpMs(10_000L)); // the next jump is the base again
    }

    /** Ages the last touch of the fast seek, so its idle limit is that far in the past. */
    private static void ageTheTouch(PlayerData data, long msAgo) throws Exception {
        Field field = PlayerData.class.getDeclaredField("mSeekBoostTouchedMs");
        field.setAccessible(true);
        field.setLong(data, System.currentTimeMillis() - msAgo);
    }

    private static PlayerData getData() {
        return PlayerData.instance(RuntimeEnvironment.getApplication());
    }
}