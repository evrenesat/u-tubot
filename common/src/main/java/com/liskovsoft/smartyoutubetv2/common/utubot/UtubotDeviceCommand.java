package com.liskovsoft.smartyoutubetv2.common.utubot;

import androidx.annotation.Nullable;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.IOException;
import java.util.ArrayList;
import java.util.List;

/**
 * One frame of the device command channel (`GET /v1/device/commands`, ai/CONTRACT.md "Device commands"): the id, the
 * action, its plain arguments and how long it may still be used. Pure, so the parse is tested without the framework.
 */
public final class UtubotDeviceCommand {
    public static final String SHOW_BRIEFING = "show_briefing";
    static final String ID_RE = "^[A-Za-z0-9_-]{1,64}$";
    static final String ACTION_RE = "^[A-Za-z0-9_-]{1,64}$";

    public final String id;
    public final String action;
    public final JSONObject args;
    public final long expiresMs;

    public UtubotDeviceCommand(String id, String action, JSONObject args, long expiresMs) {
        this.id = id;
        this.action = action;
        this.args = args;
        this.expiresMs = expiresMs;
    }

    /**
     * The commands of one poll answer (`{"commands":[{"id","action","args","expires_ms"}]}`); an empty answer gives an empty list.
     * A malformed frame or a value the channel forbids gives IOException.
     */
    public static List<UtubotDeviceCommand> parseList(String json) throws IOException {
        try {
            JSONObject root = new JSONObject(json);
            JSONArray list = root.optJSONArray("commands");

            if (list == null) {
                throw new IOException("Bad commands answer");
            }

            List<UtubotDeviceCommand> commands = new ArrayList<>();

            for (int i = 0; i < list.length(); i++) {
                JSONObject frame = list.optJSONObject(i);

                if (frame == null) {
                    throw new IOException("Bad command frame");
                }

                String id = frame.optString("id", "");
                String action = frame.optString("action", "");
                JSONObject args = frame.optJSONObject("args");

                if (!id.matches(ID_RE) || !action.matches(ACTION_RE) || args == null) {
                    throw new IOException("Bad command frame");
                }

                long expiresMs = frame.optLong("expires_ms", 0);
                if (expiresMs < 0) {
                    throw new IOException("Bad command frame");
                }

                commands.add(new UtubotDeviceCommand(id, action, args, expiresMs));
            }

            return commands;
        } catch (JSONException e) {
            throw new IOException("Bad commands answer: " + e.getMessage(), e);
        }
    }

    public boolean isBriefing(@Nullable String briefingId) {
        return SHOW_BRIEFING.equals(action) && args != null && args.length() == 1
                && args.opt("briefing_id") instanceof String
                && UtubotBriefingPage.isBriefingId(args.optString("briefing_id", ""));
    }
}
