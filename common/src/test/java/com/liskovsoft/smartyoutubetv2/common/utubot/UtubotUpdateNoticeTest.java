package com.liskovsoft.smartyoutubetv2.common.utubot;

import org.junit.Test;

import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

/**
 * When the update notice may appear: only for a channel version whose versionCode is above the installed one, whatever the names say,
 * and the long poll announcement triggers a check only for such a version, once.
 */
public class UtubotUpdateNoticeTest {
    @Test
    public void theVersionCodeDecidesNotTheName() {
        // the same name, a newer code (a -dev suffix or an older manifest shares the name): a notice
        assertTrue(UtubotUpdateChecker.isNewer(100, 101, false));
        // a "newer" name with a code that is not above the installed: none
        assertFalse(UtubotUpdateChecker.isNewer(100, 100, true));
        assertFalse(UtubotUpdateChecker.isNewer(100, 90, true));
        // a manifest without a code falls back to the name
        assertTrue(UtubotUpdateChecker.isNewer(100, 0, true));
        assertFalse(UtubotUpdateChecker.isNewer(100, 0, false));
    }

    @Test
    public void aDownloadedFileThatIsNotAboveTheInstalledCodeIsNoUpdate() {
        assertFalse(UtubotUpdateChecker.isFileNewer(100, 100));
        assertFalse(UtubotUpdateChecker.isFileNewer(100, 99));
        assertTrue(UtubotUpdateChecker.isFileNewer(100, 101));
        assertTrue("an unreadable code does not block", UtubotUpdateChecker.isFileNewer(100, 0));
    }

    @Test
    public void theAnnouncementChecksOnlyForANewerVersionNotCheckedYet() {
        assertTrue(UtubotUpdates.shouldCheckFor(101, 100, 0));
        assertFalse("no newer version: no notice", UtubotUpdates.shouldCheckFor(100, 100, 0));
        assertFalse(UtubotUpdates.shouldCheckFor(99, 100, 0));
        assertFalse("none published", UtubotUpdates.shouldCheckFor(0, 100, 0));
        assertFalse("this run already checked for it", UtubotUpdates.shouldCheckFor(101, 100, 101));
        assertTrue("a release after that one is checked again", UtubotUpdates.shouldCheckFor(102, 100, 101));
        assertFalse("an installed code that cannot be read never triggers", UtubotUpdates.shouldCheckFor(101, 0, 0));
    }

    @Test
    public void theMenuAndTheNoticeShareTheRule() {
        assertTrue(UtubotUpdateState.isNewer(101, 100));
        assertFalse("after the install the same record reads up to date", UtubotUpdateState.isNewer(101, 101));
        assertFalse(UtubotUpdateState.isNewer(0, 100));
    }
}
