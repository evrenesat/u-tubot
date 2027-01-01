package com.liskovsoft.smartyoutubetv2.common.utubot;

import org.json.JSONObject;

/**
 * What the TV does with one command from the channel and what state it acknowledges (ai/CONTRACT.md "Device commands").
 * A command the TV cannot carry out is `unsupported`; a show_briefing with a missing or unsafe id is `failed`; a briefing
 * the app opened is `done`. Pure except for the opener the TV supplies.
 */
public final class UtubotCommandExecutor {
    public static final String DONE = "done";
    public static final String FAILED = "failed";
    public static final String UNSUPPORTED = "unsupported";

    public interface Opener {
        boolean open(String briefingId);
    }

    private UtubotCommandExecutor() {
    }

    public static String execute(UtubotDeviceCommand command, Opener opener) {
        if (command == null) {
            return FAILED;
        }

        if (!UtubotDeviceCommand.SHOW_BRIEFING.equals(command.action)) {
            return UNSUPPORTED;
        }

        JSONObject args = command.args;

        if (command.expiresMs <= 0 || args == null || args.length() != 1 || !args.has("briefing_id")
                || !(args.opt("briefing_id") instanceof String)) {
            return FAILED;
        }

        String briefingId = args.optString("briefing_id", "");

        if (!UtubotBriefingPage.isBriefingId(briefingId)) {
            return FAILED;
        }

        return opener != null && opener.open(briefingId) ? DONE : FAILED;
    }
}
