package com.liskovsoft.smartyoutubetv2.common.prefs;

import com.liskovsoft.smartyoutubetv2.common.utils.Utils;

import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

/**
 * The fast seek is temporary: it is never saved, and a clear turns it off so the next video starts with the normal step.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class PlayerDataSeekBoostClearTest {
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
    public void jump_isTenTimesTheStepWhileOn() {
        PlayerData data = getData();
        data.setSeekIncrementMs(10_000);
        data.setSeekBoostEnabled(true);

        assertEquals(100_000, data.nextSeekJumpMs());
    }

    @Test
    public void jump_isTheStepWhenOff() {
        PlayerData data = getData();
        data.setSeekIncrementMs(10_000);

        assertEquals(10_000, data.nextSeekJumpMs());
    }

    @Test
    public void clear_turnsTheBoostOff() {
        PlayerData data = getData();
        data.setSeekBoostEnabled(true);

        data.clearSeekBoost();

        assertFalse(data.isSeekBoostEnabled());
    }

    @Test
    public void clear_isNotSaved() {
        PlayerData data = getData();
        data.setSeekBoostEnabled(true);

        data.clearSeekBoost();
        data.onProfileChanged();

        assertFalse(data.isSeekBoostEnabled());
    }

    @Test
    public void boost_isOnAfterSet() {
        PlayerData data = getData();
        data.setSeekBoostEnabled(true);

        assertTrue(data.isSeekBoostEnabled());
    }

    private static PlayerData getData() {
        return PlayerData.instance(RuntimeEnvironment.getApplication());
    }
}
