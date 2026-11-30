package com.liskovsoft.smartyoutubetv2.common.utubot.cache;

import org.junit.Test;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertTrue;

/** The order the downloader fetches in: playhead to the end then the start; the kept parts of a cut in play order first */
public class FilmCacheOrderTest {
    private static final long SIZE = 100_000_000L;
    private static final long DURATION_MS = 100_000_000L; // one byte per ms: the arithmetic reads off directly
    private static final long PAD = FilmCacheOrder.PAD_MS;

    private static long[] r(long from, long to) {
        return new long[]{from, to};
    }

    private static List<String> show(List<long[]> ranges) {
        List<String> out = new ArrayList<>();

        for (long[] range : ranges) {
            out.add(range[0] + "-" + range[1]);
        }

        return out;
    }

    @Test
    public void noCutGoesFromThePlayheadToTheEndThenTheStart() {
        List<long[]> order = FilmCacheOrder.order(SIZE, DURATION_MS, 30_000_000L, null, true);

        assertEquals(Arrays.asList("30000000-100000000", "0-30000000"), show(order));
    }

    @Test
    public void noCutFromTheStartIsOneRange() {
        assertEquals(Arrays.asList("0-100000000"), show(FilmCacheOrder.order(SIZE, DURATION_MS, 0, null, true)));
    }

    @Test
    public void keptPartsComeInPlayOrderFromThePlayhead() {
        // parts 10-20 M, 40-50 M, 70-80 M; the playhead is inside the second one
        List<long[]> kept = Arrays.asList(r(10_000_000L, 20_000_000L), r(40_000_000L, 50_000_000L), r(70_000_000L, 80_000_000L));
        List<long[]> order = FilmCacheOrder.order(SIZE, DURATION_MS, 45_000_000L, kept, false);

        assertEquals(Arrays.asList(
                "45000000-" + (50_000_000L + PAD),
                (70_000_000L - PAD) + "-" + (80_000_000L + PAD),
                (10_000_000L - PAD) + "-" + (20_000_000L + PAD),
                (40_000_000L - PAD) + "-45000000"), show(order));
    }

    @Test
    public void theDroppedRangesFollowTheKeptPartsOnlyWhenAsked() {
        List<long[]> kept = Arrays.asList(r(20_000_000L, 30_000_000L));
        List<long[]> without = FilmCacheOrder.order(SIZE, DURATION_MS, 0, kept, false);
        List<long[]> with = FilmCacheOrder.order(SIZE, DURATION_MS, 0, kept, true);

        assertEquals(Arrays.asList("19990000-30010000"), show(without));
        assertEquals(Arrays.asList("19990000-30010000", "0-19990000", "30010000-100000000"), show(with));
    }

    @Test
    public void overlappingPaddedPartsAreMerged() {
        List<long[]> kept = Arrays.asList(r(20_000_000L, 25_000_000L), r(25_005_000L, 35_000_000L));
        List<long[]> bytes = FilmCacheOrder.keptBytes(SIZE, DURATION_MS, kept);

        assertEquals(1, bytes.size());
        assertEquals(20_000_000L - PAD, bytes.get(0)[0]);
        assertEquals(35_000_000L + PAD, bytes.get(0)[1]);
    }

    @Test
    public void aheadIsWhatIsStillToPlay() {
        List<long[]> kept = Arrays.asList(r(10_000_000L, 20_000_000L), r(70_000_000L, 80_000_000L));

        assertEquals(1, FilmCacheOrder.ahead(SIZE, DURATION_MS, 40_000_000L, kept).size());
        assertEquals(2, FilmCacheOrder.ahead(SIZE, DURATION_MS, 0, kept).size());
        assertEquals(SIZE - 30_000_000L, FilmCacheOrder.total(FilmCacheOrder.ahead(SIZE, DURATION_MS, 30_000_000L, null)));
    }

    @Test
    public void aPartAtTheEdgesStaysInsideTheFile() {
        List<long[]> order = FilmCacheOrder.order(SIZE, DURATION_MS, 0, Arrays.asList(r(0, 5_000_000L), r(95_000_000L, 100_000_000L)), false);

        assertEquals(0, order.get(0)[0]);
        assertTrue(order.get(1)[1] <= SIZE);
    }

    @Test
    public void truncateKeepsTheFirstBytes() {
        List<long[]> cut = FilmCacheOrder.truncate(Arrays.asList(r(0, 10), r(50, 80)), 25);

        assertEquals(Arrays.asList("0-10", "50-65"), show(cut));
    }

    @Test
    public void unknownSizeOrLengthGivesNothing() {
        assertTrue(FilmCacheOrder.order(0, DURATION_MS, 0, null, true).isEmpty());
        assertTrue(FilmCacheOrder.order(SIZE, 0, 0, null, true).isEmpty());
    }
}
