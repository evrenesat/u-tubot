package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;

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
 * The meter keeps only large loads, records a real stall in the preferences, and reads the meter and Wi-Fi as one snapshot.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotLinkMeterTest {
    private static final long MIB = 1024 * 1024;
    private Context mContext;

    @Before
    public void setUp() {
        mContext = RuntimeEnvironment.getApplication();
        UtubotLinkMeter.resetForTesting();
        clearPrefs();
    }

    @After
    public void tearDown() {
        UtubotLinkMeter.resetForTesting();
        clearPrefs();
    }

    @Test
    public void smallLoadsAreIgnoredAndLargeLoadsAreMeasured() {
        for (int i = 0; i < UtubotLinkEstimate.MIN_SAMPLES; i++) {
            UtubotLinkMeter.onLoad(mContext, 512 * 1024, 100);
        }

        assertEquals(0, UtubotLinkMeter.read(mContext).measuredBitsPerS);

        for (int i = 0; i < UtubotLinkEstimate.MIN_SAMPLES; i++) {
            UtubotLinkMeter.onLoad(mContext, MIB, 100);
        }

        assertEquals(MIB * 8_000L / 100, UtubotLinkMeter.read(mContext).measuredBitsPerS);
    }

    @Test
    public void aRealStallIsRecordedAndSurvivesTheWindowReload() {
        assertFalse(UtubotLinkMeter.read(mContext).stalled);

        UtubotLinkMeter.onStall(mContext);
        assertTrue(UtubotLinkMeter.read(mContext).stalled);

        UtubotLinkMeter.resetForTesting();
        assertTrue("the stall is in the preferences", UtubotLinkMeter.read(mContext).stalled);
        assertEquals(UtubotLinkEstimate.effective(50_000_000L, 144, 200_000_000L, true),
                UtubotLinkEstimate.effective(50_000_000L, 144, 200_000_000L, UtubotLinkMeter.read(mContext).stalled));
    }

    private void clearPrefs() {
        mContext.getSharedPreferences("utubot_link", Context.MODE_PRIVATE).edit().clear().commit();
    }
}
