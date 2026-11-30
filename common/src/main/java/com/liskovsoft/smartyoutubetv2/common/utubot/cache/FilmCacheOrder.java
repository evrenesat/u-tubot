package com.liskovsoft.smartyoutubetv2.common.utubot.cache;

import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.List;

/**
 * In what order the downloader fetches a film. Without a cut: from the playhead to the end, then the start. With a cut: the kept
 * parts in play order from the playhead (the part the playhead is in first, then the later ones, then the earlier ones), then, when
 * the whole file fits, the dropped ranges the same way. Positions in the file are estimated from the time (size / duration), padded
 * so a variable bitrate does not leave the edge of a part uncached.
 */
public final class FilmCacheOrder {
    /** Added to both ends of a kept part: the bytes of a time are an estimate */
    public static final long PAD_MS = 10_000;

    private FilmCacheOrder() {
    }

    public static long byteAt(long sizeBytes, long durationMs, long ms) {
        if (sizeBytes <= 0 || durationMs <= 0) {
            return 0;
        }

        long clamped = Math.min(durationMs, Math.max(0, ms));

        return sizeBytes * clamped / durationMs; // a film is under 1e12 bytes and 1e8 ms: no overflow
    }

    /** The kept parts of a cut ([from, to) in ms) as sorted, merged, padded byte ranges */
    public static List<long[]> keptBytes(long sizeBytes, long durationMs, List<long[]> keptMs) {
        List<long[]> ranges = new ArrayList<>();

        for (long[] part : keptMs) {
            long from = byteAt(sizeBytes, durationMs, part[0] - PAD_MS);
            long to = byteAt(sizeBytes, durationMs, part[1] + PAD_MS);

            if (to > from) {
                ranges.add(new long[]{from, to});
            }
        }

        Collections.sort(ranges, Comparator.comparingLong(range -> range[0]));
        List<long[]> merged = new ArrayList<>();

        for (long[] range : ranges) {
            long[] last = merged.isEmpty() ? null : merged.get(merged.size() - 1);

            if (last != null && range[0] <= last[1]) {
                last[1] = Math.max(last[1], range[1]);
            } else {
                merged.add(range);
            }
        }

        return merged;
    }

    /**
     * @param keptMs the cut's kept parts in ms, or null/empty for none
     * @param includeRest also the ranges the cut drops, after the kept parts
     * @return byte ranges [from, to) in download order
     */
    public static List<long[]> order(long sizeBytes, long durationMs, long positionMs, List<long[]> keptMs, boolean includeRest) {
        List<long[]> result = new ArrayList<>();

        if (sizeBytes <= 0 || durationMs <= 0) {
            return result;
        }

        long position = Math.min(sizeBytes, byteAt(sizeBytes, durationMs, positionMs));
        boolean hasCut = keptMs != null && !keptMs.isEmpty();
        List<long[]> kept = hasCut ? keptBytes(sizeBytes, durationMs, keptMs) : Collections.singletonList(new long[]{0, sizeBytes});

        for (long[] range : kept) {
            range[1] = Math.min(range[1], sizeBytes);
        }

        appendFrom(result, kept, position);

        if (hasCut && includeRest) {
            appendFrom(result, gaps(kept, sizeBytes), position);
        }

        return result;
    }

    /** What is still to play: the ranges (kept parts of a cut, else the file) from the position on, in play order */
    public static List<long[]> ahead(long sizeBytes, long durationMs, long positionMs, List<long[]> keptMs) {
        long position = Math.min(sizeBytes, byteAt(sizeBytes, durationMs, positionMs));
        List<long[]> result = new ArrayList<>();

        for (long[] range : order(sizeBytes, durationMs, positionMs, keptMs, false)) {
            if (range[0] >= position) {
                result.add(range);
            }
        }

        return result;
    }

    /** The ranges at or after the position first (the first one clipped to it), then those before it */
    private static void appendFrom(List<long[]> out, List<long[]> ranges, long position) {
        for (long[] range : ranges) {
            if (range[1] > position) {
                out.add(new long[]{Math.max(range[0], position), range[1]});
            }
        }

        for (long[] range : ranges) {
            if (range[0] < position) {
                out.add(new long[]{range[0], Math.min(range[1], position)});
            }
        }
    }

    private static List<long[]> gaps(List<long[]> kept, long sizeBytes) {
        List<long[]> gaps = new ArrayList<>();
        long at = 0;

        for (long[] range : kept) {
            if (range[0] > at) {
                gaps.add(new long[]{at, range[0]});
            }

            at = Math.max(at, range[1]);
        }

        if (at < sizeBytes) {
            gaps.add(new long[]{at, sizeBytes});
        }

        return gaps;
    }

    public static long total(List<long[]> ranges) {
        long sum = 0;

        for (long[] range : ranges) {
            sum += range[1] - range[0];
        }

        return sum;
    }

    /** The first ranges that add up to at most {@code maxBytes}, the last one cut short */
    public static List<long[]> truncate(List<long[]> ranges, long maxBytes) {
        List<long[]> result = new ArrayList<>();
        long left = maxBytes;

        for (long[] range : ranges) {
            if (left <= 0) {
                break;
            }

            long length = Math.min(left, range[1] - range[0]);
            result.add(new long[]{range[0], range[0] + length});
            left -= length;
        }

        return result;
    }
}
