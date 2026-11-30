package com.liskovsoft.smartyoutubetv2.common.utubot.cache;

import android.net.Uri;

import androidx.annotation.Nullable;

import com.google.android.exoplayer2.upstream.DataSource;
import com.google.android.exoplayer2.upstream.DataSpec;
import com.google.android.exoplayer2.upstream.TransferListener;

import java.io.IOException;
import java.util.List;
import java.util.Map;

/** A data source that tells how many bytes came through it, to measure the speed of the link and the share the cache answered */
final class FilmCacheCounting implements DataSource {
    interface Sink {
        void onBytes(long bytes);
    }

    private final DataSource mSource;
    private final Sink mSink;

    FilmCacheCounting(DataSource source, Sink sink) {
        mSource = source;
        mSink = sink;
    }

    @Override
    public void addTransferListener(TransferListener transferListener) {
        mSource.addTransferListener(transferListener);
    }

    @Override
    public long open(DataSpec dataSpec) throws IOException {
        return mSource.open(dataSpec);
    }

    @Override
    public int read(byte[] buffer, int offset, int readLength) throws IOException {
        int count = mSource.read(buffer, offset, readLength);

        if (count > 0) {
            mSink.onBytes(count);
        }

        return count;
    }

    @Nullable
    @Override
    public Uri getUri() {
        return mSource.getUri();
    }

    @Override
    public Map<String, List<String>> getResponseHeaders() {
        return mSource.getResponseHeaders();
    }

    @Override
    public void close() throws IOException {
        mSource.close();
    }
}
