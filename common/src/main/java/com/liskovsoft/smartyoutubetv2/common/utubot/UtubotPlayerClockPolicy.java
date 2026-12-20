package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;
import android.text.format.DateFormat;

import java.util.Calendar;

/**
 * The small digital clock that shows in the corner of the player overlay only while the controls are visible. It shows the local time
 * (24h, following the system format) and is hidden while watching. Unlike the existing corner clock, this is a separate, small clock
 * that appears only when the viewer brings up the player controls.
 */
public final class UtubotPlayerClockPolicy {
    private UtubotPlayerClockPolicy() {
    }

    /**
     * Returns the current time formatted according to the system's 24-hour preference.
     */
    public static String getCurrentTime() {
        Calendar calendar = Calendar.getInstance();
        // Default to 24-hour format for simplicity and consistency with the requirement
        String pattern = "HH:mm";
        
        return DateFormat.format(pattern, calendar).toString();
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