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
import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

/**
 * The buffer against the byte cap: the player loads while its load control says so. The default stream is 20 Mbit/s here (a 100 Mbit/s
 * remux would need 375 MB for the time target of 30 s and run the test JVM out of memory, which is the point of the cap); the link is
 * faster, so the time target alone holds 75 MB and with a cap of 20 MB the buffer stops at the cap.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class TimedLoadControlTest {
    private static final long BYTES_PER_SECOND = 20_000_000L / 8;
    private static final int SEGMENT = 64 * 1024;

    @Test
    public void withoutTheCapTheBufferFollowsTheTimeTarget() {
        Fill fill = fill(new DefaultLoadControlWrapper(Long.MAX_VALUE), BYTES_PER_SECOND);

        assertTrue("time target only: " + fill.heldMb + " MB", fill.heldMb > 70);
    }

    @Test
    public void theCapStopsTheBufferAndItsBackBufferGivesWay() {
        long cap = 20 * MIB;
        Fill fill = fill(new DefaultLoadControlWrapper(cap), BYTES_PER_SECOND);

        assertTrue("capped: " + fill.heldMb + " MB", fill.heldMb <= 20 + 1);
    }

    @Test
    public void aFilmAtItsBitrateStopsAtTheCapAndAnotherVideoKeepsTheDefault() {
        long cap = 128 * MIB;
        long filmBitsPerS = 53_687_091L;

        try {
            FilmBufferPlan.setFilmBitsPerS(filmBitsPerS);
            Fill film = fill(new DefaultLoadControlWrapper(cap), filmBitsPerS / 8);
            assertTrue("film cap: " + film.heldMb + " MB", film.heldMb <= 128 + 1);
        } finally {
            FilmBufferPlan.setFilmBitsPerS(0);
        }

        Fill defaultFill = fill(new DefaultLoadControlWrapper(cap), BYTES_PER_SECOND);
        assertTrue("default: " + defaultFill.heldMb + " MB", defaultFill.heldMb > 70);
    }

    @Test
    public void aFilmStartsAfterTwentySecondsAndResumesAfterFifteenWhenTheCapHoldsThat() {
        FilmBufferPlan.setFilmBitsPerS(30_000_000L);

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

    @Test
    public void aFilmWhoseCapHoldsLessThanTwentySecondsStillStarts() {
        long cap = 128 * MIB;
        long bitsPerS = 60_000_000L; // above cap * 8 / 20 s (53.7 Mbit/s)

        try {
            FilmBufferPlan.setFilmBitsPerS(bitsPerS);
            DefaultLoadControlWrapper wrapper = new DefaultLoadControlWrapper(cap);
            Fill fill = fill(wrapper, bitsPerS / 8);

            assertTrue("stopped at the cap: " + fill.heldMb + " MB", fill.heldMb <= 128 + 1);
            assertTrue("cap holds less than 20 s: " + fill.bufferedUs / 1_000_000 + " s", fill.bufferedUs < 20_000_000L);
            assertTrue("starts though the cap holds less than 20 s", wrapper.shouldStart(fill.bufferedUs, false));
            assertTrue("starts after a rebuffer too", wrapper.shouldStart(fill.bufferedUs, true));
        } finally {
            FilmBufferPlan.setFilmBitsPerS(0);
        }
    }

    @Test
    public void aFilmStartsWhenTheCapHoldsItAtAMidFilmHighBitrateScene() {
        long cap = 128 * MIB;

        try {
            FilmBufferPlan.setFilmBitsPerS(30_000_000L); // average bitrate: the threshold is still 20 s
            assertEquals(FilmBufferPlan.MIN_BUFFER_MS, FilmBufferPlan.startMs(30_000_000L, cap, false));

            DefaultLoadControlWrapper wrapper = new DefaultLoadControlWrapper(cap);
            Fill scene = fill(wrapper, 80_000_000L / 8); // a mid-film scene at 80 Mbit/s

            assertTrue("scene fills the cap under 20 s: " + scene.bufferedUs / 1_000_000 + " s", scene.bufferedUs < 20_000_000L);
            assertTrue("starts when loading is held by the cap", wrapper.shouldStart(scene.bufferedUs, false));
            assertTrue("starts after a rebuffer when held by the cap", wrapper.shouldStart(scene.bufferedUs, true));
        } finally {
            FilmBufferPlan.setFilmBitsPerS(0);
        }
    }

    @Test
    public void filmLoadingStopsAtTheTargetAndResumesOnlyBelowItsBand() {
        long cap = 132 * MIB;
        long bitsPerS = 4_800_000L;

        try {
            FilmBufferPlan.setFilmBitsPerS(bitsPerS);
            int targetMs = FilmBufferPlan.targetMs(bitsPerS, cap);
            long targetUs = targetMs * 1000L;
            long resumeUs = targetUs - FilmBufferPlan.HYSTERESIS_MS * 1000L;
            TimedLoadControl control = new TimedLoadControl(new DefaultLoadControl.Builder().createDefaultLoadControl(), cap);

            assertTrue(control.shouldContinueLoading(targetUs - 1_000_000L, 1f));
            assertFalse("stops at the target", control.shouldContinueLoading(targetUs, 1f));
            assertFalse("stays off just below the target", control.shouldContinueLoading(targetUs - 1_000_000L, 1f));
            assertTrue("resumes below the hysteresis band", control.shouldContinueLoading(resumeUs - 1_000L, 1f));
        } finally {
            FilmBufferPlan.setFilmBitsPerS(0);
        }
    }

    private static Fill fill(DefaultLoadControlWrapper control, long bytesPerSecond) {
        List<Allocation> held = new ArrayList<>();
        long bufferedUs = 0;

        while (control.shouldLoad(bufferedUs)) {
            held.add(control.allocate());
            bufferedUs += SEGMENT * 1_000_000L / bytesPerSecond;
        }

        return new Fill(held.size() * (long) SEGMENT / MIB, bufferedUs);
    }

    private static final class Fill {
        final long heldMb;
        final long bufferedUs;

        Fill(long heldMb, long bufferedUs) {
            this.heldMb = heldMb;
            this.bufferedUs = bufferedUs;
        }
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

        boolean shouldStart(long bufferedUs, boolean rebuffering) {
            return mControl.shouldStartPlayback(bufferedUs, 1f, rebuffering);
        }

        Allocation allocate() {
            return mControl.getAllocator().allocate();
        }
    }
}
