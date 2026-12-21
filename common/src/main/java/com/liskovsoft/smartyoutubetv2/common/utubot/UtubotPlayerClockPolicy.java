package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;
import android.text.format.DateFormat;

import java.text.SimpleDateFormat;
import java.util.Calendar;
import java.util.Locale;

/**
 * The small digital clock that shows in the corner of the player overlay only while the controls are visible. It shows the local
 * time in the system's format — 24-hour or 12-hour, the device setting's choice — and is hidden while watching. It is separate
 * from the Clock button's corner clock (top right, always visible, its own setting): this one appears only while the viewer has
 * the player controls up, so both can be on without one replacing the other.
 */
public final class UtubotPlayerClockPolicy {
    private UtubotPlayerClockPolicy() {
    }

    /**
     * Returns the current time in the system's 12/24-hour format ({@code "14:05"} or {@code "2:05 PM"}).
     */
    public static String getCurrentTime(Context context) {
        return format(Calendar.getInstance(), DateFormat.is24HourFormat(context));
    }

    /**
     * The clock's text for one moment: 24-hour ({@code "14:05"}) or 12-hour ({@code "2:05 PM"}), the system's choice.
     */
    static String format(Calendar calendar, boolean is24Hour) {
        String pattern = is24Hour ? "HH:mm" : "h:mm a";
        return new SimpleDateFormat(pattern, Locale.getDefault()).format(calendar.getTime());
    }

    /**
     * Returns whether the player clock should be visible given the controls visibility state.
     *
     * @param controlsVisible whether the player controls are currently visible
     * @return true if the clock should be shown, false otherwise
     */
    public static boolean shouldShowClock(boolean controlsVisible) {
        return controlsVisible;
    }
}
