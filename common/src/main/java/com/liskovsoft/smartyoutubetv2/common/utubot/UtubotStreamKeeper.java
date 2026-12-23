package com.liskovsoft.smartyoutubetv2.common.utubot;

import androidx.annotation.Nullable;

import java.util.Locale;

/** Derives the addon id that stored stream signatures are keyed by. */
public final class UtubotStreamKeeper {
    private UtubotStreamKeeper() {
    }

    /** The host of an addon address, lower case; never the path or a key. Empty when the address is not one */
    public static String addonId(@Nullable String addonUrl) {
        String text = addonUrl == null ? "" : addonUrl.trim();
        int scheme = text.indexOf("://");

        if (scheme >= 0) {
            text = text.substring(scheme + 3);
        }

        int end = text.length();

        for (char c : new char[] {'/', '?', '#', '@'}) {
            int at = text.indexOf(c);

            if (at >= 0 && at < end) {
                end = at;
            }
        }

        int colon = text.indexOf(':');

        if (colon >= 0 && colon < end) {
            end = colon;
        }

        return text.substring(0, end).toLowerCase(Locale.US);
    }
}
