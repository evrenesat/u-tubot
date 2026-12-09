package com.liskovsoft.smartyoutubetv2.common.utubot;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

import org.junit.Test;

public class UtubotBriefingPageTest {
    private static final String BASE = "https://utubot.example.com";

    @Test
    public void theDemoPageIsTheTemplateWithTheFixtureQuery() {
        assertEquals("https://utubot.example.com/briefing/?demo=1", UtubotBriefingPage.demoUrl(BASE));
    }

    @Test
    public void aTrailingSlashOrAPortOnTheBaseIsKept() {
        assertEquals("https://utubot.example.com/briefing/?demo=1", UtubotBriefingPage.demoUrl(BASE + "/"));
        assertEquals("http://127.0.0.1:18790/briefing/?demo=1", UtubotBriefingPage.demoUrl("http://127.0.0.1:18790"));
    }

    @Test
    public void anAddressUnderAPathOnTheBaseIsReplacedByTheTemplatePath() {
        assertEquals("https://utubot.example.com/briefing/?demo=1", UtubotBriefingPage.demoUrl(BASE + "/v1/me?x=1"));
    }

    @Test
    public void anEmptyOrUnparsableBaseGivesNoPage() {
        assertNull(UtubotBriefingPage.demoUrl(null));
        assertNull(UtubotBriefingPage.demoUrl(""));
        assertNull(UtubotBriefingPage.demoUrl("   "));
        assertNull(UtubotBriefingPage.demoUrl("not a url"));
    }

    @Test
    public void thePageIsOnTheBackendOrigin() {
        assertTrue(UtubotBriefingPage.isOwnOrigin(BASE, BASE + "/briefing/?demo=1"));
        assertTrue(UtubotBriefingPage.isOwnOrigin(BASE, BASE + "/ui/briefing/js/main.js"));
    }

    @Test
    public void anotherHostPortOrSchemeIsRefused() {
        assertFalse(UtubotBriefingPage.isOwnOrigin(BASE, "https://example.com/"));
        assertFalse(UtubotBriefingPage.isOwnOrigin(BASE, "https://utubot.example.com.evil.net/briefing/"));
        assertFalse(UtubotBriefingPage.isOwnOrigin(BASE, "https://utubot.example.com:8443/briefing/"));
        assertFalse(UtubotBriefingPage.isOwnOrigin(BASE, "http://utubot.example.com/briefing/"));
    }

    @Test
    public void anEmptyOrUnparsableAddressIsRefused() {
        assertFalse(UtubotBriefingPage.isOwnOrigin(BASE, null));
        assertFalse(UtubotBriefingPage.isOwnOrigin(BASE, ""));
        assertFalse(UtubotBriefingPage.isOwnOrigin(BASE, "file:///data/data/dev.utubot.tv/files/x.html"));
        assertFalse(UtubotBriefingPage.isOwnOrigin(null, BASE + "/briefing/"));
        assertFalse(UtubotBriefingPage.isOwnOrigin("", BASE + "/briefing/"));
    }
}
