package com.liskovsoft.smartyoutubetv2.common.utubot;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import java.io.IOException;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertTrue;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotDeviceCommandTest {
    @Test
    public void thePollAnswerIsParsedIntoCommands() throws Exception {
        List<UtubotDeviceCommand> commands = UtubotDeviceCommand.parseList(
                "{\"commands\":[{\"id\":\"0123456789ab\",\"action\":\"show_briefing\","
                        + "\"args\":{\"briefing_id\":\"brief-01\"},\"expires_ms\":9000},"
                        + "{\"id\":\"0123456789ac\",\"action\":\"pause\",\"args\":{},\"expires_ms\":8000}]}");

        assertEquals(2, commands.size());
        assertEquals("0123456789ab", commands.get(0).id);
        assertEquals("show_briefing", commands.get(0).action);
        assertEquals("brief-01", commands.get(0).args.getString("briefing_id"));
        assertEquals(9000, commands.get(0).expiresMs);
        assertTrue(commands.get(0).isBriefing("brief-01"));
        assertEquals("pause", commands.get(1).action);
    }

    @Test
    public void anEmptyPollAnswerIsNoCommands() throws Exception {
        assertEquals(0, UtubotDeviceCommand.parseList("{\"commands\":[]}").size());
    }

    @Test
    public void malformedFramesAreRefused() {
        assertBad("{}");
        assertBad("{\"commands\":[{\"id\":\"0123456789ab\"}]}");
        assertBad("{\"commands\":[{\"id\":\"bad id\",\"action\":\"pause\",\"args\":{},\"expires_ms\":1}]}");
        assertBad("{\"commands\":[{\"id\":\"0123456789ab\",\"action\":\"pause\",\"args\":{},\"expires_ms\":-1}]}");
        assertBad("not json");
    }

    private static void assertBad(String json) {
        try {
            UtubotDeviceCommand.parseList(json);
        } catch (IOException expected) {
            return;
        }
        throw new AssertionError("accepted: " + json);
    }
}
