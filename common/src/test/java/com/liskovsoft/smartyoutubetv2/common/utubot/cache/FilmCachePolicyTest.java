package com.liskovsoft.smartyoutubetv2.common.utubot.cache;

import com.google.android.exoplayer2.upstream.DataSpec;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import java.io.File;
import java.util.Arrays;
import java.util.Collections;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotEquals;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

/** The cache key, the caps and the guard, the gate and the speed meter */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class FilmCachePolicyTest {
    private static final long GIB = FilmCacheLimits.GIB;

    @Test
    public void theKeyIsTheReleaseNotTheAddress() {
        FilmCacheKey one = new FilmCacheKey("f482197efd5");
        DataSpec a = new DataSpec(android.net.Uri.parse("https://host-a/d/abc/file.mkv"), 0, 100, null);
        DataSpec b = new DataSpec(android.net.Uri.parse("https://host-b/d/zzz/file.mkv?x=1"), 4096, 100, "other");

        assertEquals(one.buildCacheKey(a), one.buildCacheKey(b));
        assertNotEquals(one.key(), new FilmCacheKey("f515ee2b825").key());
    }

    @Test
    public void theInternalBufferIsAShareOfTheFreeSpaceBetweenAFloorAndACeiling() {
        assertEquals(100 * GIB, FilmCacheLimits.removableCapBytes(100, 512 * GIB));
        assertEquals("auto is 80 % of the stick", 80 * 512 * GIB / 100, FilmCacheLimits.removableCapBytes(FilmCacheLimits.AUTO_GB, 512 * GIB));
        assertEquals("15 % of 40 GB", 6 * GIB, FilmCacheLimits.internalCapBytes(40 * GIB));
        assertEquals("15 % of 50 GB", 15 * GIB / 2, FilmCacheLimits.internalCapBytes(50 * GIB));
        assertEquals("ceiling", 8 * GIB, FilmCacheLimits.internalCapBytes(400 * GIB));
        assertEquals("floor", 6 * GIB, FilmCacheLimits.internalCapBytes(10 * GIB));
        assertEquals(75 * GIB, FilmCacheLimits.windowBytes(100 * GIB));
    }

    @Test
    public void theCacheNeverTakesTheLastFreeSpace() {
        // 50 GB cap, 20 GB used, 5 GB free, 1 GB must stay free: 20 + 4 = 24 GB
        assertEquals(24 * GIB, FilmCacheLimits.effectiveCap(50 * GIB, 20 * GIB, 5 * GIB, FilmCacheLimits.MIN_FREE_BYTES));
        // plenty free: the cap
        assertEquals(50 * GIB, FilmCacheLimits.effectiveCap(50 * GIB, 20 * GIB, 400 * GIB, FilmCacheLimits.MIN_FREE_BYTES));
        // less free than the reserve: what is held stays, nothing new
        assertEquals(20 * GIB, FilmCacheLimits.effectiveCap(50 * GIB, 20 * GIB, GIB / 2, FilmCacheLimits.MIN_FREE_BYTES));
    }

    @Test
    public void aWholeFilmFitsOnlyWithinTheCap() {
        assertTrue(FilmCacheLimits.fitsWhole(30 * GIB, 50 * GIB));
        assertFalse(FilmCacheLimits.fitsWhole(60 * GIB, 50 * GIB));
        assertFalse(FilmCacheLimits.fitsWhole(0, 50 * GIB));
    }

    @Test
    public void theGuardKeepsTheWholeFilmOrWhatIsAhead() {
        FilmCacheGuard guard = new FilmCacheGuard();
        String key = FilmCacheKey.of("f1");

        assertFalse(guard.isProtected(key, 0, 10));

        guard.pin(key, true, 0, null);
        assertTrue(guard.isProtected(key, 0, 10));
        assertFalse(guard.isProtected(FilmCacheKey.of("f2"), 0, 10));

        long playhead = 10L * GIB;
        guard.pin(key, false, playhead, Collections.singletonList(new long[]{0, 1000}));
        assertTrue(guard.isProtected(key, playhead, 10));
        assertTrue(guard.isProtected(key, playhead - FilmCacheGuard.BACK_MARGIN_BYTES + 1, 10));
        assertFalse(guard.isProtected(key, 5 * GIB, 10));
        assertTrue("a kept part of the cut stays", guard.isProtected(key, 500, 10));

        guard.clear();
        assertFalse(guard.isProtected(key, 0, 10));
    }

    @Test
    public void theGateWaitsForAHealthyBufferWhilePlayingAndOpensWhenPaused() {
        FilmCacheGate gate = new FilmCacheGate();

        assertFalse("playing with a low buffer", gate.isOpen(true, false, 3_000, false));
        assertFalse(gate.isOpen(true, false, 14_000, false));
        assertTrue(gate.isOpen(true, false, 15_000, false));
        assertTrue("hysteresis", gate.isOpen(true, false, 9_000, false));
        assertFalse(gate.isOpen(true, false, 7_000, false));
        assertTrue("paused", gate.isOpen(false, false, 0, false));
        assertFalse(gate.isOpen(true, false, 0, false));
        assertTrue("waiting for the cache", gate.isOpen(true, true, 0, false));
        assertTrue("buffer reaches the end", gate.isOpen(true, false, 0, true));
    }

    @Test
    public void theSpeedCountsOnlyTheBusySeconds() {
        FilmCacheSpeed speed = new FilmCacheSpeed();
        long t = 1_000_000_000L;

        assertEquals(0.0, speed.bytesPerSecond(t), 0.0);

        speed.record(10_000_000, t);
        speed.record(20_000_000, t + 1_000);
        // five idle seconds do not lower it
        assertEquals(15_000_000.0, speed.bytesPerSecond(t + 6_000), 1.0);
        // old bins fall out
        assertEquals(0.0, speed.bytesPerSecond(t + 60_000), 0.0);
    }

    @Test
    public void aRemovableVolumeIsPreferredWhenMounted() {
        File internal = new File("/data/files");
        FilmCacheStorage.Volume emulated = new FilmCacheStorage.Volume(new File("/storage/emulated/0/Android/data/x/files"), false, true);
        FilmCacheStorage.Volume stick = new FilmCacheStorage.Volume(new File("/storage/1234-ABCD/Android/data/x/files"), true, true);
        FilmCacheStorage.Volume pulled = new FilmCacheStorage.Volume(new File("/storage/1234-ABCD/Android/data/x/files"), true, false);

        FilmCacheStorage.Location usb = FilmCacheStorage.choose(Arrays.asList(emulated, stick), internal);
        assertTrue(usb.removable);
        assertEquals(new File("/storage/1234-ABCD/Android/data/x/files/film_cache"), usb.dir);

        FilmCacheStorage.Location fallback = FilmCacheStorage.choose(Arrays.asList(emulated, pulled), internal);
        assertFalse(fallback.removable);
        assertEquals(new File("/data/files/film_cache"), fallback.dir);
        assertFalse(FilmCacheStorage.choose(Collections.emptyList(), internal).removable);
    }

    @Test
    public void theCacheIsOnAndOnAutoSizeUntilTheViewerChangesIt() {
        com.liskovsoft.smartyoutubetv2.common.utubot.UtubotSettings settings =
                com.liskovsoft.smartyoutubetv2.common.utubot.UtubotSettings.instance(org.robolectric.RuntimeEnvironment.application);

        assertTrue(settings.isFilmCacheEnabled());
        assertEquals(FilmCacheLimits.AUTO_GB, settings.getFilmCacheGb());
        settings.setFilmCacheEnabled(false);
        assertFalse(settings.isFilmCacheEnabled());
        settings.setFilmCacheEnabled(true);
    }

    @Test
    public void theVolumeNameComesFromTheAppFolderPath() {
        assertEquals("0BA7-78B4", FilmCacheText.volumeName("/storage/0BA7-78B4/Android/data/dev.utubot.tv/files"));
        assertEquals("/data/user/0/x/files", FilmCacheText.volumeName("/data/user/0/x/files"));
    }

    @Test
    public void theTotalOfAContentRangeIsRead() {
        java.util.Map<String, java.util.List<String>> headers = new java.util.HashMap<>();
        headers.put("content-range", Collections.singletonList("bytes 0-0/2147483648"));

        assertEquals(2147483648L, FilmCacheSession.totalFrom(headers));
        assertEquals(-1, FilmCacheSession.totalFrom(Collections.emptyMap()));
    }

    /** The add-on's clip of a refused request is not the film: nothing of it is cached under the release's key */
    @Test
    public void aClipOfARefusedAccountIsNeverCached() {
        android.content.Context context = org.robolectric.RuntimeEnvironment.getApplication();

        assertNull(FilmCache.instance(context).open(film("https://torrentio.strem.fun/videos/blocked_access_v2.mp4"), () -> null));
        assertNull(FilmCache.instance(context).session());
        // the cache is on and ready, so the clip is what it refused
        assertNotNull(FilmCache.instance(context).open(film("https://real-debrid.example/d/ABC/Movie.mkv"), () -> null));
    }

    private static com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmPlay film(String url) {
        return new com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmPlay("tt1234567", "movie", "tt1234567", "Heat", "", 0, 0, url,
                "Heat 1080p", 0, 150_000);
    }
}
