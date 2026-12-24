package com.liskovsoft.smartyoutubetv2.common.exoplayer.other;

import org.junit.Test;

import static com.liskovsoft.smartyoutubetv2.common.exoplayer.other.LoadBudget.MIB;
import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

/**
 * The byte cap of the buffer: a 4K remux must not fill the heap before the time target is reached
 */
public class LoadBudgetTest {
    private static final long GIB = 1024 * MIB;

    @Test
    public void theCapFollowsTheRamAndTheHeapWithinBounds() {
        assertEquals(LoadBudget.MIN_CAP_BYTES, LoadBudget.capBytes(512 * MIB, 512 * MIB));
        assertEquals(2 * GIB / 18, LoadBudget.capBytes(2 * GIB, 1024 * MIB * 4));
        assertEquals(LoadBudget.MAX_CAP_BYTES, LoadBudget.capBytes(16 * GIB, 2048 * MIB));
        assertEquals(256 * MIB / 3, LoadBudget.capBytes(8 * GIB, 256 * MIB));
        assertEquals(LoadBudget.MIN_CAP_BYTES, LoadBudget.capBytes(-1, 64 * MIB));
    }

    @Test
    public void loadingStopsAtTheCapButNeverStarvesThePlayback() {
        long cap = 100 * MIB;

        assertTrue(LoadBudget.allowsLoading(true, 50 * MIB, cap, 20_000_000));
        assertFalse(LoadBudget.allowsLoading(true, 100 * MIB, cap, 20_000_000));
        assertTrue("under 4 s ahead it goes on", LoadBudget.allowsLoading(true, 120 * MIB, cap, 1_000_000));
        assertFalse("the player's own time target still rules", LoadBudget.allowsLoading(false, 10 * MIB, cap, 20_000_000));
    }

    @Test
    public void loadingHeldByTheCapIsKnown() {
        long cap = 100 * MIB;

        assertTrue(LoadBudget.heldByCap(100 * MIB, cap, 20_000_000));
        assertFalse("under 4 s ahead the loading goes on", LoadBudget.heldByCap(120 * MIB, cap, 1_000_000));
        assertFalse("below the cap it is not the cap holding", LoadBudget.heldByCap(50 * MIB, cap, 20_000_000));
    }

    @Test
    public void theBackBufferGivesWayOverHalfTheCap() {
        assertEquals(50_000_000L, LoadBudget.backBufferUs(50_000_000L, 40 * MIB, 100 * MIB));
        assertEquals(0L, LoadBudget.backBufferUs(50_000_000L, 60 * MIB, 100 * MIB));
    }
}
