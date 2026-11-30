package com.liskovsoft.smartyoutubetv2.common.utubot.cache;

import com.google.android.exoplayer2.upstream.cache.CacheSpan;
import com.google.android.exoplayer2.upstream.cache.SimpleCache;

import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import java.io.File;
import java.io.FileOutputStream;
import java.nio.file.Files;
import java.util.concurrent.atomic.AtomicLong;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

/** Eviction: least recently used first, the film that plays is never evicted, the cap can shrink with the free space */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class PinnedLruEvictorTest {
    private static final int SPAN = 100;
    private final AtomicLong mMax = new AtomicLong(300);
    private final FilmCacheGuard mGuard = new FilmCacheGuard();
    private File mDir;
    private PinnedLruEvictor mEvictor;
    private SimpleCache mCache;

    @Before
    public void setUp() throws Exception {
        mDir = Files.createTempDirectory("film-cache-test").toFile();
        mEvictor = new PinnedLruEvictor(mMax::get, mGuard);
        mCache = new SimpleCache(mDir, mEvictor);
    }

    @After
    public void tearDown() {
        mCache.release();

        File[] files = mDir.listFiles();

        if (files != null) {
            for (File file : files) {
                file.delete();
            }
        }

        mDir.delete();
    }

    private void put(String release, long position) throws Exception {
        String key = FilmCacheKey.of(release);
        CacheSpan hole = mCache.startReadWriteNonBlocking(key, position);
        File file = mCache.startFile(key, position, SPAN);

        try (FileOutputStream out = new FileOutputStream(file)) {
            out.write(new byte[SPAN]);
        }

        mCache.commitFile(file, SPAN);
        mCache.releaseHoleSpan(hole);
        Thread.sleep(2); // distinct touch times
    }

    private boolean has(String release, long position) {
        return mCache.isCached(FilmCacheKey.of(release), position, SPAN);
    }

    @Test
    public void theLeastRecentlyUsedGoesFirst() throws Exception {
        put("a", 0);
        put("b", 0);
        put("c", 0);
        put("d", 0);

        assertFalse("the oldest is evicted", has("a", 0));
        assertTrue(has("b", 0) && has("c", 0) && has("d", 0));
        assertEquals(300, mEvictor.usedBytes());
        assertEquals(1, mEvictor.evictions());
        assertEquals(SPAN, mEvictor.evictedBytes());
    }

    @Test
    public void theFilmThatPlaysIsNeverEvicted() throws Exception {
        mGuard.pin(FilmCacheKey.of("a"), true, 0, null);
        put("a", 0);
        put("b", 0);
        put("c", 0);
        put("d", 0);
        put("e", 0);

        assertTrue("pinned though the oldest", has("a", 0));
        assertFalse(has("b", 0));
        assertFalse(has("c", 0));
        assertEquals(300, mEvictor.usedBytes());
    }

    @Test
    public void whenOnlyTheFilmThatPlaysIsLeftTheCacheStaysOverTheCap() throws Exception {
        mGuard.pin(FilmCacheKey.of("a"), true, 0, null);
        put("a", 0);
        put("a", 100);
        put("a", 200);
        put("a", 300);

        assertTrue(has("a", 0) && has("a", 100) && has("a", 200) && has("a", 300));
        assertEquals(400, mEvictor.usedBytes());
        assertTrue(mEvictor.blocked() > 0);
        assertEquals(0, mEvictor.evictions());
    }

    @Test
    public void rangesBehindThePlayheadAreEvictedWhenTheFilmDoesNotFit() throws Exception {
        long far = 10L * FilmCacheLimits.GIB;
        mGuard.pin(FilmCacheKey.of("a"), false, far, null);
        put("a", 0);            // far behind the playhead
        put("a", far);          // at the playhead
        put("a", far + 100);    // ahead
        put("b", 0);

        assertFalse("behind the playhead goes first", has("a", 0));
        assertTrue(has("a", far) && has("a", far + 100));
        assertTrue(has("b", 0));
    }

    @Test
    public void aShrinkingCapEvictsOnTheNextWrite() throws Exception {
        put("a", 0);
        put("b", 0);
        put("c", 0);
        mMax.set(100); // the volume filled up

        put("d", 0);

        assertEquals(100, mEvictor.usedBytes());
        assertTrue(has("d", 0));
    }

    @Test
    public void aSpanOfTheSameReleaseIsFoundWhateverTheAddress() throws Exception {
        put("a", 0);

        assertTrue(mCache.isCached(new FilmCacheKey("a").key(), 0, SPAN));
    }
}
