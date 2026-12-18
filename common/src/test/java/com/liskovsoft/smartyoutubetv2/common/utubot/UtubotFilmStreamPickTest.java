package com.liskovsoft.smartyoutubetv2.common.utubot;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotRealDebridClient.Stream;

import org.junit.Test;

import java.util.Arrays;
import java.util.Collections;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertSame;

/**
 * The Cuts button of the details page and Play ask the same rule for the stream, so a cut is built for the stream that plays.
 */
public class UtubotFilmStreamPickTest {
    private final Stream mBest = new Stream("Movie 2160p", "https://h/best", 2160, 9_000);
    private final Stream mSecond = new Stream("Movie 1080p", "https://h/second", 1080, 4_000);
    private final Stream mThird = new Stream("Movie 720p", "https://h/third", 720, 2_000);
    private final Stream mUncached = new Stream("Movie 1080p", "https://h/u", 1080, 3_000, true);
    private final List<Stream> mList = Arrays.asList(mBest, mSecond, mThird, mUncached);

    @Test
    public void withoutAChoice_playAndCutsGetTheBestStream() throws Exception {
        assertSame(mBest, UtubotFilmStreamPick.resolve(mList, null, s -> false, null));
    }

    @Test
    public void aStreamRealDebridStillDownloads_isPassedOverTheSameWayForPlayAndForCuts() throws Exception {
        UtubotRealDebridClient.PlaceholderCheck best = s -> s == mBest;

        Stream forPlay = UtubotFilmStreamPick.resolve(mList, null, best, null);
        Stream forCuts = UtubotFilmStreamPick.resolve(mList, null, best, null);

        assertSame(mSecond, forPlay);
        assertSame(forPlay, forCuts); // the bug: Cuts took the first cached one, Play the next playable one
    }

    @Test
    public void aChosenStreamWinsForBoth() throws Exception {
        assertSame(mThird, UtubotFilmStreamPick.resolve(mList, mThird, s -> false, null));
    }

    @Test
    public void aChosenStreamThatIsAPlaceholder_movesOnToTheNextOne() throws Exception {
        assertSame(mThird, UtubotFilmStreamPick.resolve(mList, mSecond, s -> s == mSecond, null));
    }

    @Test
    public void anUncachedStreamIsNeverTakenByItself() throws Exception {
        assertNull(UtubotFilmStreamPick.resolve(Collections.singletonList(mUncached), null, s -> false, null));
        assertNull(UtubotFilmStreamPick.best(Collections.singletonList(mUncached)));
    }

    @Test
    public void theReleaseOfACutIsTheStreamWithTheSameNameAndSize() {
        assertSame(mSecond, UtubotFilmStreamPick.release(mList, "Movie 1080p|4000"));
        assertNull(UtubotFilmStreamPick.release(mList, "Movie 1080p|3000")); // the uncached entry is not offered
        assertNull(UtubotFilmStreamPick.release(mList, "Other|1"));
        assertEquals("Movie 1080p|4000", UtubotFilmStreamPick.releaseKeyOf(mSecond));
    }
}
