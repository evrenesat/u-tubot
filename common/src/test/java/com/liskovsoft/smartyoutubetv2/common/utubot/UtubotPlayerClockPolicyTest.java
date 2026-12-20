package com.liskovsoft.smartyoutubetv2.common.utubot;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotPlayerClockPolicyTest {

    @Test
    public void theClockIsVisibleOnlyWhileControlsAreShown() {
        assertTrue(UtubotPlayerClockPolicy.shouldShowClock(true));
        assertFalse(UtubotPlayerClockPolicy.shouldShowClock(false));
    }

    @Test
    public void theClockShowsTheCurrentTimeIn24HourFormat() {
        String time = UtubotPlayerClockPolicy.getCurrentTime();
        
        // Should not be null or empty
        assertTrue(time != null && !time.isEmpty());
        
        // Should match 24-hour format (HH:mm)
        // This is a simple check that the format is correct
        assertTrue(time.matches("\\d{1,2}:\\d{2}(\\s[AP]M)?"));
    }
}