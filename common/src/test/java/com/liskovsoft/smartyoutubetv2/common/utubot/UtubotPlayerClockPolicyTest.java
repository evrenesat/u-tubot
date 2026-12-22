package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;
import android.provider.Settings;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import java.util.Calendar;
import java.util.Locale;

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
    public void theClockShowsTheTimeIn24HourFormat() {
        assertEquals("14:05", formatAt(14, 5, true));
    }

    @Test
    public void theClockShowsTheTimeIn12HourFormat() {
        assertEquals("2:05 PM", formatAt(14, 5, false));
    }

    @Test
    public void theClockFollowsTheSystemFormat() {
        Context context = RuntimeEnvironment.getApplication();
        Settings.System.putString(context.getContentResolver(), Settings.System.TIME_12_24, "12");
        String twelveHour = UtubotPlayerClockPolicy.getCurrentTime(context);
        assertTrue(twelveHour, twelveHour.matches("\\d{1,2}:\\d{2} [AP]M"));

        Settings.System.putString(context.getContentResolver(), Settings.System.TIME_12_24, "24");
        String twentyFourHour = UtubotPlayerClockPolicy.getCurrentTime(context);
        assertTrue(twentyFourHour, twentyFourHour.matches("\\d{2}:\\d{2}"));
    }

    /** The clock's text for one fixed moment (14:05 local), in the given system format. */
    private static String formatAt(int hour, int minute, boolean is24Hour) {
        Locale previous = Locale.getDefault();
        Locale.setDefault(Locale.US);
        try {
            Calendar calendar = Calendar.getInstance();
            calendar.clear();
            calendar.set(2026, Calendar.DECEMBER, 20, hour, minute, 0);
            return UtubotPlayerClockPolicy.format(calendar, is24Hour);
        } finally {
            Locale.setDefault(previous);
        }
    }
}
