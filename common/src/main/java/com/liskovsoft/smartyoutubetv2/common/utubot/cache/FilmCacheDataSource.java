package com.liskovsoft.smartyoutubetv2.common.utubot.cache;

import android.net.Uri;

import androidx.annotation.Nullable;

import com.google.android.exoplayer2.C;
import com.google.android.exoplayer2.upstream.DataSource;
import com.google.android.exoplayer2.upstream.DataSpec;
import com.google.android.exoplayer2.upstream.TransferListener;

import java.io.IOException;
import java.util.List;
import java.util.Map;

/**
 * A film's data source over the cache that never lets a broken cache stop the playback. When the volume of the cache goes away (a
 * pulled USB stick) or the cache cannot be read, the read goes on from the stream itself at the place it had reached, and the cache
 * stays out until the volume is back.
 */
public final class FilmCacheDataSource implements DataSource {
    /** The state of the cache's storage */
    public interface Health {
        /** The cache can be used now */
        boolean isUsable();

        /** Something failed: checks the storage and reports whether the cache is still usable */
        boolean checkAfterFailure(IOException error);
    }

    private final DataSource mCached;
    private final DataSource mUpstream;
    private final Health mHealth;
    private DataSource mCurrent;
    private DataSpec mSpec;
    private long mRead;
    private boolean mOnUpstream;

    public FilmCacheDataSource(DataSource cached, DataSource upstream, Health health) {
        mCached = cached;
        mUpstream = upstream;
        mHealth = health;
    }

    @Override
    public void addTransferListener(TransferListener transferListener) {
        mCached.addTransferListener(transferListener);
        mUpstream.addTransferListener(transferListener);
    }

    @Override
    public long open(DataSpec dataSpec) throws IOException {
        mSpec = dataSpec;
        mRead = 0;
        mOnUpstream = !mHealth.isUsable();

        if (!mOnUpstream) {
            try {
                mCurrent = mCached;
                return mCached.open(dataSpec);
            } catch (IOException e) {
                closeQuietly(mCached);

                if (mHealth.checkAfterFailure(e)) {
                    throw e;
                }

                mOnUpstream = true;
            }
        }

        mCurrent = mUpstream;
        return mUpstream.open(dataSpec);
    }

    @Override
    public int read(byte[] buffer, int offset, int readLength) throws IOException {
        try {
            int count = mCurrent.read(buffer, offset, readLength);

            if (count > 0) {
                mRead += count;
            }

            return count;
        } catch (IOException e) {
            if (mOnUpstream || mHealth.checkAfterFailure(e)) {
                throw e;
            }

            closeQuietly(mCached);
            mOnUpstream = true;
            mCurrent = mUpstream;
            long length = mSpec.length == C.LENGTH_UNSET ? C.LENGTH_UNSET : mSpec.length - mRead;
            mUpstream.open(new DataSpec(mSpec.uri, mSpec.httpMethod, mSpec.httpBody, mSpec.absoluteStreamPosition + mRead,
                    mSpec.position + mRead, length, mSpec.key, mSpec.flags));

            return mUpstream.read(buffer, offset, readLength);
        }
    }

    @Nullable
    @Override
    public Uri getUri() {
        return mCurrent != null ? mCurrent.getUri() : null;
    }

    @Override
    public Map<String, List<String>> getResponseHeaders() {
        return mCurrent != null ? mCurrent.getResponseHeaders() : java.util.Collections.emptyMap();
    }

    @Override
    public void close() throws IOException {
        DataSource current = mCurrent;
        mCurrent = null;

        if (current != null) {
            current.close();
        }
    }

    private static void closeQuietly(DataSource source) {
        try {
            source.close();
        } catch (IOException e) {
            // already failing
        }
    }

    public boolean isOnUpstream() {
        return mOnUpstream;
    }
}
