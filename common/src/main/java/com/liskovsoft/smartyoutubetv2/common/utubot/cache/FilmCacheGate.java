package com.liskovsoft.smartyoutubetv2.common.utubot.cache;

/**
 * When the downloader may use the link. While the film plays it waits for the player's own buffer to be healthy, so the download
 * never takes bandwidth from the playback; a paused or waiting player leaves the link to it.
 */
public final class FilmCacheGate {
    /** The download starts when the player has this much buffered ... */
    public static final long OPEN_AT_MS = 15_000;
    /** ... and stops when the buffer falls below this */
    public static final long CLOSE_BELOW_MS = 8_000;
    private boolean mOpen;

    /**
     * @param playWhenReady the viewer wants it playing (not paused)
     * @param waiting "Wait and play" is waiting for the cache
     * @param bufferedAheadMs what the player has buffered ahead of the playhead
     * @param atEnd the buffer reaches the end of the file: nothing is left to load
     */
    public synchronized boolean isOpen(boolean playWhenReady, boolean waiting, long bufferedAheadMs, boolean atEnd) {
        if (!playWhenReady || waiting || atEnd) {
            mOpen = true;
        } else if (mOpen) {
            mOpen = bufferedAheadMs >= CLOSE_BELOW_MS;
        } else {
            mOpen = bufferedAheadMs >= OPEN_AT_MS;
        }

        return mOpen;
    }
}
