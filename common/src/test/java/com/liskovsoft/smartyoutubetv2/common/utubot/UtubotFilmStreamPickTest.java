package com.liskovsoft.smartyoutubetv2.common.utubot;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotRdRefusal.Reason;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotRealDebridClient.Stream;

import org.junit.Test;

import java.util.Arrays;
import java.util.Collections;
import java.util.List;
import java.util.concurrent.atomic.AtomicInteger;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertSame;

/**
 * The Cuts button of the details page and Play ask the same rule for the stream, so a cut is built for the stream that plays. A clip of
 * the add-on is passed over for the next stream; a refusal of the account (blocked, limit) ends the walk, because every further stream is
 * refused the same way.
 */
public class UtubotFilmStreamPickTest {
    private final Stream mBest = new Stream("Movie 2160p", "https://h/best", 2160, 9_000);
    private final Stream mSecond = new Stream("Movie 1080p", "https://h/second", 1080, 4_000);
    private final Stream mThird = new Stream("Movie 720p", "https://h/third", 720, 2_000);
    private final Stream mUncached = new Stream("Movie 1080p", "https://h/u", 1080, 3_000, true);
    private final List<Stream> mList = Arrays.asList(mBest, mSecond, mThird, mUncached);

    @Test
    public void withoutAChoice_playAndCutsGetTheBestStream() {
        assertSame(mBest, UtubotFilmStreamPick.resolve(mList, null, s -> null, null).stream);
    }

    @Test
    public void aStreamRealDebridStillDownloads_isPassedOverTheSameWayForPlayAndForCuts() {
        UtubotRealDebridClient.PlaceholderCheck best = s -> s == mBest ? Reason.DOWNLOADING : null;

        UtubotRealDebridClient.Pick forPlay = UtubotFilmStreamPick.resolve(mList, null, best, null);
        UtubotRealDebridClient.Pick forCuts = UtubotFilmStreamPick.resolve(mList, null, best, null);

        assertSame(mSecond, forPlay.stream);
        assertSame(forPlay.stream, forCuts.stream); // the bug: Cuts took the first cached one, Play the next playable one
    }

    @Test
    public void aChosenStreamWinsForBoth() {
        assertSame(mThird, UtubotFilmStreamPick.resolve(mList, mThird, s -> null, null).stream);
    }

    @Test
    public void aChosenStreamThatIsAPlaceholder_movesOnToTheNextOne() {
        assertSame(mThird, UtubotFilmStreamPick.resolve(mList, mSecond, s -> s == mSecond ? Reason.FAILED : null, null).stream);
    }

    @Test
    public void anUncachedStreamIsNeverTakenByItself() {
        assertNull(UtubotFilmStreamPick.resolve(Collections.singletonList(mUncached), null, s -> null, null).stream);
        assertNull(UtubotFilmStreamPick.best(Collections.singletonList(mUncached)));
    }

    @Test
    public void aRefusedAccountEndsTheWalkAndNoFurtherStreamIsAsked() {
        for (Reason reason : new Reason[]{Reason.BLOCKED, Reason.LIMIT}) {
            AtomicInteger asked = new AtomicInteger();
            UtubotRealDebridClient.PlaceholderCheck refused = s -> {
                asked.incrementAndGet();

                return reason;
            };

            UtubotRealDebridClient.Pick pick = UtubotFilmStreamPick.resolve(mList, null, refused, null);

            assertNull(pick.stream);
            assertEquals(reason, pick.refused);
            assertEquals("every further stream is one more refused request", 1, asked.get());
        }
    }

    @Test
    public void aClipOfAFileThatIsNotReady_passesOverAndTheWalkGoesOn() {
        AtomicInteger asked = new AtomicInteger();
        UtubotRealDebridClient.PlaceholderCheck clip = s -> {
            asked.incrementAndGet();

            return asked.get() < 3 ? Reason.DOWNLOADING : null;
        };

        assertSame(mThird, UtubotFilmStreamPick.resolve(mList, null, clip, null).stream);
        assertEquals(3, asked.get());
    }

    @Test
    public void theReleaseOfACutIsTheStreamWithTheSameNameAndSize() {
        assertSame(mSecond, UtubotFilmStreamPick.release(mList, "Movie 1080p|4000"));
        assertNull(UtubotFilmStreamPick.release(mList, "Movie 1080p|3000")); // the uncached entry is not offered
        assertNull(UtubotFilmStreamPick.release(mList, "Other|1"));
        assertEquals("Movie 1080p|4000", UtubotFilmStreamPick.releaseKeyOf(mSecond));
    }
}