package com.liskovsoft.smartyoutubetv2.common.exoplayer.other;

/**
 * The memory the player may hold in its buffer. ExoPlayer buffers by time, so a 4K remux of 60 to 100 Mbit/s would fill 200 to 400 MB
 * in 30 s on the Java heap. The byte cap stops the loading earlier; the time target still applies below it.
 */
final class LoadBudget {
    static final long MIB = 1024 * 1024;
    static final long MIN_CAP_BYTES = 48 * MIB;
    static final long MAX_CAP_BYTES = 160 * MIB;
    /** Of the device's RAM, as the buffer's share (the same share the highest buffer setting uses) */
    static final int RAM_DIVISOR = 18;
    /** Of the app's heap limit */
    static final int HEAP_DIVISOR = 3;
    /** Under this much buffered ahead the loading goes on even at the cap: the playback must not starve */
    static final long MIN_AHEAD_US = 4_000_000L;

    private LoadBudget() {
    }

    /**
     * @param ramBytes  the device's RAM, 0 or less when unknown
     * @param heapBytes the app's heap limit
     */
    static long capBytes(long ramBytes, long heapBytes) {
        long byHeap = heapBytes / HEAP_DIVISOR;
        long cap = ramBytes > 0 ? Math.min(ramBytes / RAM_DIVISOR, byHeap) : byHeap;

        return Math.max(MIN_CAP_BYTES, Math.min(MAX_CAP_BYTES, cap));
    }

    /**
     * @param allocatedBytes what the buffer holds
     * @param capBytes the byte cap
     * @param bufferedAheadUs how much is buffered ahead
     * @return whether the cap, not the time target, is holding the loading back
     */
    static boolean heldByCap(long allocatedBytes, long capBytes, long bufferedAheadUs) {
        return allocatedBytes >= capBytes && bufferedAheadUs >= MIN_AHEAD_US;
    }

    /**
     * @param wanted whether the time target of the player's own load control wants more
     * @return whether to load: not at the cap, unless the buffer ahead is nearly empty
     */
    static boolean allowsLoading(boolean wanted, long allocatedBytes, long capBytes, long bufferedAheadUs) {
        return wanted && !heldByCap(allocatedBytes, capBytes, bufferedAheadUs);
    }

    /**
     * The back buffer is dropped while the memory is over half of the cap, so it does not take the forward buffer's room
     */
    static long backBufferUs(long requestedUs, long allocatedBytes, long capBytes) {
        return allocatedBytes > capBytes / 2 ? 0 : requestedUs;
    }
}
