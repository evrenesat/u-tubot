package com.liskovsoft.smartyoutubetv2.common.utubot.cache;

import android.net.Uri;

import androidx.annotation.Nullable;

import com.google.android.exoplayer2.C;
import com.google.android.exoplayer2.upstream.DataSource;
import com.google.android.exoplayer2.upstream.DataSpec;
import com.google.android.exoplayer2.upstream.TransferListener;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import java.io.IOException;
import java.util.Collections;
import java.util.List;
import java.util.Map;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;
import static org.junit.Assert.fail;

/** A pulled stick or a failing cache never stops the playback: the read goes on from the stream at the place it had reached */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class FilmCacheDataSourceTest {
    private static final Uri URI = Uri.parse("https://host/file.mkv");

    /** Serves bytes whose value is the absolute position, and fails after a number of them when asked to */
    private static final class Fake implements DataSource {
        final String name;
        long failAfter = Long.MAX_VALUE;
        long position;
        long served;
        DataSpec opened;
        boolean failOpen;
        int opens;

        Fake(String name) {
            this.name = name;
        }

        @Override
        public void addTransferListener(TransferListener transferListener) {
        }

        @Override
        public long open(DataSpec dataSpec) throws IOException {
            opens++;

            if (failOpen) {
                throw new IOException(name + " open");
            }

            opened = dataSpec;
            position = dataSpec.position;
            served = 0;

            return dataSpec.length;
        }

        @Override
        public int read(byte[] buffer, int offset, int readLength) throws IOException {
            if (served >= failAfter) {
                throw new IOException(name + " read");
            }

            int count = (int) Math.min(readLength, Math.min(failAfter - served, 4));

            for (int i = 0; i < count; i++) {
                buffer[offset + i] = (byte) (position + i);
            }

            position += count;
            served += count;

            return count;
        }

        @Nullable
        @Override
        public Uri getUri() {
            return URI;
        }

        @Override
        public Map<String, List<String>> getResponseHeaders() {
            return Collections.emptyMap();
        }

        @Override
        public void close() {
        }
    }

    private static final class Health implements FilmCacheDataSource.Health {
        boolean usable = true;
        boolean volumeStillThere = true;

        @Override
        public boolean isUsable() {
            return usable;
        }

        @Override
        public boolean checkAfterFailure(IOException error) {
            usable = volumeStillThere;

            return volumeStillThere;
        }
    }

    @Test
    public void aStickPulledMidReadContinuesFromTheStreamAtTheSamePlace() throws Exception {
        Fake cache = new Fake("cache");
        Fake stream = new Fake("stream");
        Health health = new Health();
        FilmCacheDataSource source = new FilmCacheDataSource(cache, stream, health);
        byte[] buffer = new byte[64];

        source.open(new DataSpec(URI, 1000, 1000, "k"));
        assertEquals(4, source.read(buffer, 0, 4));
        assertEquals(4, source.read(buffer, 0, 4));

        cache.failAfter = 8;
        health.volumeStillThere = false;

        assertEquals("served by the stream", 4, source.read(buffer, 0, 4));
        assertTrue(source.isOnUpstream());
        assertEquals(1008, stream.opened.position);
        assertEquals(1000 - 8, stream.opened.length);
        assertEquals((byte) 1008, buffer[0]);
    }

    @Test
    public void aNetworkErrorWithTheStickThereIsNotHiddenAsACacheFailure() throws Exception {
        Fake cache = new Fake("cache");
        Health health = new Health();
        FilmCacheDataSource source = new FilmCacheDataSource(cache, new Fake("stream"), health);

        source.open(new DataSpec(URI, 0, C.LENGTH_UNSET, "k"));
        cache.failAfter = 0;

        try {
            source.read(new byte[8], 0, 4);
            fail("the error must reach the player");
        } catch (IOException expected) {
            assertFalse(source.isOnUpstream());
        }
    }

    @Test
    public void anOpenWithoutTheStickPlaysFromTheStream() throws Exception {
        Fake cache = new Fake("cache");
        Fake stream = new Fake("stream");
        Health health = new Health();
        health.usable = false;
        FilmCacheDataSource source = new FilmCacheDataSource(cache, stream, health);

        source.open(new DataSpec(URI, 500, 100, "k"));

        assertEquals(0, cache.opens);
        assertEquals(1, stream.opens);
        assertEquals(4, source.read(new byte[8], 0, 4));
    }

    @Test
    public void aFailedOpenOnAGoneVolumeFallsBack() throws Exception {
        Fake cache = new Fake("cache");
        cache.failOpen = true;
        Fake stream = new Fake("stream");
        Health health = new Health();
        health.volumeStillThere = false;
        FilmCacheDataSource source = new FilmCacheDataSource(cache, stream, health);

        source.open(new DataSpec(URI, 0, 100, "k"));

        assertTrue(source.isOnUpstream());
        assertEquals(1, stream.opens);
    }
}
