package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotRdRefusal.Reason;

import org.junit.After;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

/**
 * The add-on's clips: every address under its {@code /videos/} path is one, whatever its name, and the name says why. A blocked account
 * and a reached limit are the two that end the walk over a film's streams.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotRdRefusalTest {
    private static final String ADDON = "https://torrentio.strem.fun";

    @After
    public void tearDown() {
        UtubotPlayerLog.useForTesting(null);
    }

    @Test
    public void everyClipOfTheAddOnIsARefusalWithItsReason() {
        assertEquals(Reason.BLOCKED, UtubotRdRefusal.of(ADDON + "/videos/blocked_access_v2.mp4"));
        assertEquals(Reason.LIMIT, UtubotRdRefusal.of(ADDON + "/videos/limits_exceeded_v2.mp4"));
        assertEquals(Reason.DOWNLOADING, UtubotRdRefusal.of(ADDON + "/videos/downloading_v2.mp4"));
        assertEquals(Reason.FAILED, UtubotRdRefusal.of(ADDON + "/videos/download_failed_v2.mp4"));
        assertEquals(Reason.OTHER, UtubotRdRefusal.of(ADDON + "/videos/some_clip_nobody_knows.mp4"));
    }

    @Test
    public void theClipIsFoundWhereverTheAddressHidesIt() {
        assertEquals(Reason.BLOCKED, UtubotRdRefusal.of(ADDON.toUpperCase(java.util.Locale.US) + "/Videos/Blocked_Access_v2.MP4"));
        assertEquals(Reason.LIMIT, UtubotRdRefusal.of(ADDON + "/videos/limits_exceeded_v2.mp4?token=SECRETKEY123"));
        assertEquals(Reason.FAILED, UtubotRdRefusal.of(ADDON + "/videos/download_failed_v2.mp4#t"));
        assertEquals(Reason.DOWNLOADING, UtubotRdRefusal.of("/videos/downloading_v2.mp4")); // no host at all
        assertEquals(Reason.DOWNLOADING, UtubotRdRefusal.of("https://addon.example/dl/downloading_v2.mp4")); // the two clips of before
        assertEquals(Reason.FAILED, UtubotRdRefusal.of("https://addon.example/dl/download_failed_v2.mp4"));
    }

    @Test
    public void aFileThePlayerCanReadIsNoRefusal() {
        assertNull(UtubotRdRefusal.of("https://real-debrid.example/d/ABC/Movie.mkv"));
        assertNull(UtubotRdRefusal.of("https://cdn.example/Movie.1080p.BluRay.x264.mkv"));
        assertNull(UtubotRdRefusal.of("https://addon.example/stream/file/abc"));
        assertNull(UtubotRdRefusal.of(null));
        assertNull(UtubotRdRefusal.of(""));
        assertFalse(UtubotRdRefusal.isClip("https://real-debrid.example/d/ABC/Movie.mkv"));
        assertTrue(UtubotRdRefusal.isClip(ADDON + "/videos/blocked_access_v2.mp4"));
    }

    @Test
    public void onlyTheAccountRefusalsEndTheWalk() {
        assertTrue(UtubotRdRefusal.stopsAccount(Reason.BLOCKED));
        assertTrue(UtubotRdRefusal.stopsAccount(Reason.LIMIT));
        assertFalse(UtubotRdRefusal.stopsAccount(Reason.DOWNLOADING));
        assertFalse(UtubotRdRefusal.stopsAccount(Reason.FAILED));
        assertFalse(UtubotRdRefusal.stopsAccount(Reason.OTHER));
        assertFalse(UtubotRdRefusal.stopsAccount(null));
    }

    @Test
    public void thePlainMessagesSayWhatToCheck() {
        Context context = RuntimeEnvironment.getApplication();

        assertEquals("Real-Debrid has blocked this account. Check your Real-Debrid account or email.",
                context.getString(UtubotRdRefusal.messageRes(Reason.BLOCKED)));
        assertEquals("Real-Debrid usage limit reached. Check your Real-Debrid account.",
                context.getString(UtubotRdRefusal.messageRes(Reason.LIMIT)));
        assertEquals(0, UtubotRdRefusal.messageRes(Reason.DOWNLOADING));
        assertEquals(0, UtubotRdRefusal.messageRes(null));
    }

    @Test
    public void theRefusalAnErrorCarriesIsTheReason() {
        assertEquals(Reason.LIMIT, UtubotRdRefusal.reasonOf(new UtubotRdRefusal.Refused(Reason.LIMIT)));
        assertEquals(Reason.BLOCKED, UtubotRdRefusal.reasonOf(new java.io.IOException("wrap", new UtubotRdRefusal.Refused(Reason.BLOCKED))));
        assertNull(UtubotRdRefusal.reasonOf(new java.io.IOException("The addon could not be reached")));
        assertEquals("Real-Debrid refused the account (limit)", new UtubotRdRefusal.Refused(Reason.LIMIT).getMessage());
    }
}