package com.liskovsoft.smartyoutubetv2.common.exoplayer.other;

import com.google.android.exoplayer2.DefaultLoadControl;
import com.google.android.exoplayer2.upstream.Allocation;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import java.util.ArrayList;
import java.util.List;

import static com.liskovsoft.smartyoutubetv2.common.exoplayer.other.LoadBudget.MIB;
import static org.junit.Assert.assertTrue;

/**
 * A 4K remux against the buffer: the player loads while its load control says so. The stream is 100 Mbit/s and the link is faster, so
 * the time target (30 s) alone would hold 375 MB; with the byte cap the buffer stops at the cap and the playback goes on.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class TimedLoadControlTest {
    private static final long BYTES_PER_SECOND = 100_000_000L / 8;
    private static final int SEGMENT = 64 * 1024;

    @Test
    public void withoutTheCapTheBufferFollowsTheTimeTarget() {
        long heldMb = fill(new DefaultLoadControlWrapper(Long.MAX_VALUE));

        assertTrue("time target only: " + heldMb + " MB", heldMb > 300);
    }

    @Test
    public void theCapStopsTheBufferAndItsBackBufferGivesWay() {
        long cap = 109 * MIB;
        long heldMb = fill(new DefaultLoadControlWrapper(cap));

        assertTrue("capped: " + heldMb + " MB", heldMb <= 109 + 1);
    }

    private static long fill(DefaultLoadControlWrapper control) {
        List<Allocation> held = new ArrayList<>();
        long bufferedUs = 0;

        while (control.shouldLoad(bufferedUs)) {
            held.add(control.allocate());
            bufferedUs += SEGMENT * 1_000_000L / BYTES_PER_SECOND;
        }

        return held.size() * (long) SEGMENT / MIB;
    }

    private static final class DefaultLoadControlWrapper {
        private final TimedLoadControl mControl;

        DefaultLoadControlWrapper(long capBytes) {
            DefaultLoadControl base = new DefaultLoadControl.Builder().setBufferDurationsMs(30_000, 30_000, 2_500, 5_000).createDefaultLoadControl();
            mControl = new TimedLoadControl(base, capBytes);
        }

        boolean shouldLoad(long bufferedUs) {
            return mControl.shouldContinueLoading(bufferedUs, 1f);
        }

        Allocation allocate() {
            return mControl.getAllocator().allocate();
        }
    }
}
