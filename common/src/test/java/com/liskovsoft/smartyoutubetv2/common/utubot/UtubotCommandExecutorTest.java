package com.liskovsoft.smartyoutubetv2.common.utubot;

import org.json.JSONObject;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import static org.junit.Assert.assertEquals;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotCommandExecutorTest {
    @Test
    public void aShowBriefingOpensTheScreenAndIsDone() throws Exception {
        UtubotDeviceCommand command = command("show_briefing", new JSONObject().put("briefing_id", "brief-01"), 5000);

        assertEquals(UtubotCommandExecutor.DONE,
                UtubotCommandExecutor.execute(command, id -> "brief-01".equals(id)));
    }

    @Test
    public void aShowBriefingThatDoesNotOpenIsFailed() throws Exception {
        UtubotDeviceCommand command = command("show_briefing", new JSONObject().put("briefing_id", "brief-01"), 5000);

        assertEquals(UtubotCommandExecutor.FAILED, UtubotCommandExecutor.execute(command, id -> false));
    }

    @Test
    public void aShowBriefingWithABadIdOrExtraArgumentsIsFailed() throws Exception {
        assertEquals(UtubotCommandExecutor.FAILED, UtubotCommandExecutor.execute(
                command("show_briefing", new JSONObject().put("briefing_id", "short"), 5000), id -> true));
        assertEquals(UtubotCommandExecutor.FAILED, UtubotCommandExecutor.execute(
                command("show_briefing", new JSONObject().put("briefing_id", "brief-01").put("extra", true), 5000), id -> true));
        assertEquals(UtubotCommandExecutor.FAILED, UtubotCommandExecutor.execute(
                command("show_briefing", new JSONObject(), 5000), id -> true));
    }

    @Test
    public void anExpiredShowBriefingIsFailed() throws Exception {
        assertEquals(UtubotCommandExecutor.FAILED, UtubotCommandExecutor.execute(
                command("show_briefing", new JSONObject().put("briefing_id", "brief-01"), 0), id -> true));
    }

    @Test
    public void anotherActionIsUnsupported() {
        assertEquals(UtubotCommandExecutor.UNSUPPORTED, UtubotCommandExecutor.execute(
                command("pause", new JSONObject(), 5000), id -> true));
    }

    private static UtubotDeviceCommand command(String action, JSONObject args, long expiresMs) {
        return new UtubotDeviceCommand("0123456789ab", action, args, expiresMs);
    }
}
