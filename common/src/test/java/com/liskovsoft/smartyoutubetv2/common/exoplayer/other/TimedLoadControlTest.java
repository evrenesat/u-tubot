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
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

/**
 * The buffer against the byte cap: the player loads while its load control says so. The stream is 20 Mbit/s here (a 100 Mbit/s remux would
 * need 375 MB for the time target of 30 s and run the test JVM out of memory, which is the point of the cap); the link is faster, so the
 * time target alone holds 75 MB and with a cap of 20 MB the buffer stops at the cap.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class TimedLoadControlTest {
    private static final long BYTES_PER_SECOND = 20_000_000L / 8;
    private static final int SEGMENT = 64 * 1024;

    @Test
    public void withoutTheCapTheBufferFollowsTheTimeTarget() {
        long heldMb = fill(new DefaultLoadControlWrapper(Long.MAX_VALUE));

        assertTrue("time target only: " + heldMb + " MB", heldMb > 70);
    }

    @Test
    public void theCapStopsTheBufferAndItsBackBufferGivesWay() {
        long cap = 20 * MIB;
        long heldMb = fill(new DefaultLoadControlWrapper(cap));

        assertTrue("capped: " + heldMb + " MB", heldMb <= 20 + 1);
    }

    @Test
    public void aFilmHoldsItsTimeTargetAtItsBitrateAndAnotherVideoKeepsTheDefault() {
        long cap = 128 * MIB;

        try {
            FilmBufferPlan.setFilmBitsPerS(53_687_091L);
            long filmHeldMb = fill(new DefaultLoadControlWrapper(cap));
            assertTrue("film time target: " + filmHeldMb + " MB", filmHeldMb < 70);
        } finally {
            FilmBufferPlan.setFilmBitsPerS(0);
        }

        long defaultHeldMb = fill(new DefaultLoadControlWrapper(cap));
        assertTrue("default: " + defaultHeldMb + " MB", defaultHeldMb > 70);
    }

    @Test
    public void aFilmStartsAfterTwentySecondsAndResumesAfterFifteenOnARebuffer() {
        FilmBufferPlan.setFilmBitsPerS(53_687_091L);

        try {
            TimedLoadControl control = new TimedLoadControl(new DefaultLoadControl.Builder().createDefaultLoadControl(), 128 * MIB);
            assertFalse(control.shouldStartPlayback(19_000_000L, 1f, false));
            assertTrue(control.shouldStartPlayback(20_000_000L, 1f, false));
            assertFalse(control.shouldStartPlayback(14_000_000L, 1f, true));
            assertTrue(control.shouldStartPlayback(15_000_000L, 1f, true));
        } finally {
            FilmBufferPlan.setFilmBitsPerS(0);
        }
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
