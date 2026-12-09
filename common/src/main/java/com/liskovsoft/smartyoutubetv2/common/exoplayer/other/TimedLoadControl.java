package com.liskovsoft.smartyoutubetv2.common.exoplayer.other;

import android.os.SystemClock;
import android.util.Log;

import com.google.android.exoplayer2.LoadControl;
import com.google.android.exoplayer2.Renderer;
import com.google.android.exoplayer2.source.TrackGroupArray;
import com.google.android.exoplayer2.trackselection.TrackSelectionArray;
import com.google.android.exoplayer2.upstream.Allocator;
import com.liskovsoft.smartyoutubetv2.common.diagnostics.LoadHolds;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotPlayerLog;

/**
 * The player's load control, whose decisions not to load are told to the timing of video starts (see LoadHolds)
 */
final class TimedLoadControl implements LoadControl {
    private static final String TAG = TimedLoadControl.class.getSimpleName();
    private static final long MEMORY_LOG_PERIOD_MS = 30_000;
    private final LoadControl mLoadControl;
    private final long mCapBytes;
    private long mLastMemoryLogMs;

    TimedLoadControl(LoadControl loadControl, long capBytes) {
        mLoadControl = loadControl;
        mCapBytes = capBytes;
    }

    @Override
    public void onPrepared() {
        mLoadControl.onPrepared();
        LoadHolds.onPrepared();
    }

    @Override
    public void onTracksSelected(Renderer[] renderers, TrackGroupArray trackGroups, TrackSelectionArray trackSelections) {
        mLoadControl.onTracksSelected(renderers, trackGroups, trackSelections);
    }

    @Override
    public void onStopped() {
        mLoadControl.onStopped();
    }

    @Override
    public void onReleased() {
        mLoadControl.onReleased();
    }

    @Override
    public Allocator getAllocator() {
        return mLoadControl.getAllocator();
    }

    @Override
    public long getBackBufferDurationUs() {
        return LoadBudget.backBufferUs(mLoadControl.getBackBufferDurationUs(), mLoadControl.getAllocator().getTotalBytesAllocated(), mCapBytes);
    }

    @Override
    public boolean retainBackBufferFromKeyframe() {
        return mLoadControl.retainBackBufferFromKeyframe();
    }

    @Override
    public boolean shouldContinueLoading(long bufferedDurationUs, float playbackSpeed) {
        long allocated = mLoadControl.getAllocator().getTotalBytesAllocated();
        long filmBitsPerS = FilmBufferPlan.filmBitsPerS();
        boolean wanted = filmBitsPerS > 0 ? bufferedDurationUs < FilmBufferPlan.targetMs(filmBitsPerS, mCapBytes) * 1000L
                : mLoadControl.shouldContinueLoading(bufferedDurationUs, playbackSpeed);
        boolean isLoading = LoadBudget.allowsLoading(wanted, allocated, mCapBytes, bufferedDurationUs);
        LoadHolds.onDecision(isLoading, bufferedDurationUs, allocated);
        logMemory(bufferedDurationUs, allocated);

        return isLoading;
    }

    @Override
    public boolean shouldStartPlayback(long bufferedDurationUs, float playbackSpeed, boolean rebuffering) {
        if (FilmBufferPlan.filmBitsPerS() > 0) {
            int neededMs = rebuffering ? FilmBufferPlan.AFTER_REBUFFER_MS : FilmBufferPlan.BUFFER_FOR_PLAYBACK_MS;
            return bufferedDurationUs >= neededMs * 1000L;
        }

        return mLoadControl.shouldStartPlayback(bufferedDurationUs, playbackSpeed, rebuffering);
    }

    /**
     * The buffer and the heap, now and then, so a report tells whether memory was short when the player stalled or died
     */
    private void logMemory(long bufferedDurationUs, long allocated) {
        long now = SystemClock.elapsedRealtime();

        if (now - mLastMemoryLogMs < MEMORY_LOG_PERIOD_MS) {
            return;
        }

        mLastMemoryLogMs = now;
        Runtime runtime = Runtime.getRuntime();
        String detail = "bufferedMs=" + bufferedDurationUs / 1000 + " bufferMb=" + allocated / LoadBudget.MIB
                + " capMb=" + mCapBytes / LoadBudget.MIB + " heapMb=" + (runtime.totalMemory() - runtime.freeMemory()) / LoadBudget.MIB
                + " heapMaxMb=" + runtime.maxMemory() / LoadBudget.MIB;
        Log.d(TAG, detail);
        UtubotPlayerLog.event("player.memory", detail);
    }
}
