package com.liskovsoft.smartyoutubetv2.common.utubot.cache;

import com.google.android.exoplayer2.upstream.HttpDataSource.InvalidResponseCodeException;

import org.junit.Test;

import java.io.IOException;
import java.util.Collections;

import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

/** The expired-link answer and when the downloader asks for a fresh link */
public class FilmCacheLinkRefreshTest {
    private static IOException httpError(int code) {
        return new InvalidResponseCodeException(code, null, Collections.emptyMap(), null);
    }

    @Test
    public void expiredLinkAnswersAreRecognised() {
        assertTrue(FilmCacheSession.isExpiredLink(httpError(403)));
        assertTrue(FilmCacheSession.isExpiredLink(httpError(404)));
        assertTrue(FilmCacheSession.isExpiredLink(httpError(410)));
        assertFalse(FilmCacheSession.isExpiredLink(httpError(500)));
        assertFalse(FilmCacheSession.isExpiredLink(new IOException("broken pipe")));
    }

    @Test
    public void aRefreshIsOnlyAskedForAnExpiredLinkWithARefresherUnderTheStreakCap() {
        IOException expired = httpError(403);

        assertFalse("no refresher", FilmCacheSession.mayRefresh(expired, false, 0));
        assertTrue(FilmCacheSession.mayRefresh(expired, true, 0));
        assertTrue(FilmCacheSession.mayRefresh(expired, true, 2));
        assertFalse("streak cap reached", FilmCacheSession.mayRefresh(expired, true, 3));
        assertFalse("not an expired link", FilmCacheSession.mayRefresh(httpError(500), true, 0));
        assertFalse(FilmCacheSession.mayRefresh(new IOException("broken pipe"), true, 0));
    }
}
