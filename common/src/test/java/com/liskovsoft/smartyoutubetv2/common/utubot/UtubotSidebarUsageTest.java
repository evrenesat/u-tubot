package com.liskovsoft.smartyoutubetv2.common.utubot;

import org.junit.Test;

import java.util.Arrays;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

public class UtubotSidebarUsageTest {
    private static final long T0 = 1_000_000_000L;
    private static final long DAY = UtubotSidebarUsage.DAY_MS;
    private static final int HOME = 1;
    private static final int SHORTS = 2;
    private static final int SUBS = 3;
    private static final int HISTORY = 4;
    private static final int LATER = 5;
    private static final int NOTIFICATIONS = 6;
    private static final int PLAYLISTS = 7;
    private static final int SETTINGS = 11;
    private static final List<Integer> ORDER = Arrays.asList(HOME, SHORTS, SUBS, HISTORY, LATER, NOTIFICATIONS, PLAYLISTS, SETTINGS);

    private static Set<Integer> none() {
        return Collections.emptySet();
    }

    private static Set<Integer> set(Integer... ids) {
        return new HashSet<>(Arrays.asList(ids));
    }

    /** The three most recent (HOME, SHORTS, SUBS) are used after the rest, which were all used at T0 */
    private static UtubotSidebarUsage usedAtT0(List<Integer> order) {
        UtubotSidebarUsage usage = new UtubotSidebarUsage();
        usage.hiddenIds(order, none(), 14, T0);
        for (int id : order) {
            usage.recordUse(id, T0);
        }
        usage.recordUse(HOME, T0 + 1);
        usage.recordUse(SHORTS, T0 + 2);
        usage.recordUse(SUBS, T0 + 3);
        return usage;
    }

    @Test
    public void newInstallHidesNothingForTheFirstPeriod() {
        UtubotSidebarUsage usage = new UtubotSidebarUsage();

        assertTrue(usage.hiddenIds(ORDER, none(), 14, T0).isEmpty());
        assertTrue(usage.hiddenIds(ORDER, none(), 14, T0 + 14 * DAY).isEmpty());
    }

    @Test
    public void thirteenDaysUnusedIsVisibleFifteenIsHidden() {
        UtubotSidebarUsage usage = usedAtT0(ORDER);

        assertFalse(usage.hiddenIds(ORDER, none(), 14, T0 + 13 * DAY).contains(HISTORY));
        assertTrue(usage.hiddenIds(ORDER, none(), 14, T0 + 15 * DAY).contains(HISTORY));
    }

    @Test
    public void atLeastThreeMostRecentStayVisibleEvenWhenOld() {
        UtubotSidebarUsage usage = usedAtT0(ORDER);

        Set<Integer> hidden = usage.hiddenIds(ORDER, none(), 14, T0 + 100 * DAY);

        assertFalse(hidden.contains(HOME));
        assertFalse(hidden.contains(SHORTS));
        assertFalse(hidden.contains(SUBS));
        assertTrue(hidden.contains(HISTORY));
        assertTrue(hidden.contains(LATER));
        assertTrue(hidden.contains(NOTIFICATIONS));
        assertTrue(hidden.contains(PLAYLISTS));
    }

    @Test
    public void protectedIdsAreNeverHidden() {
        UtubotSidebarUsage usage = usedAtT0(ORDER);

        Set<Integer> hidden = usage.hiddenIds(ORDER, set(SETTINGS, LATER), 14, T0 + 100 * DAY);

        assertFalse(hidden.contains(SETTINGS));
        assertFalse(hidden.contains(LATER));
    }

    /**
     * Pinned ids used moments ago take no recent slot. Home and Shorts are used a day ago, Subscriptions 20 days ago (past the 14-day
     * limit, but the third most recent section), History 40 days ago. Subscriptions stays visible; a pinned id counted as a recent slot
     * would push it out.
     */
    @Test
    public void pinnedItemsUsedMomentsAgoTakeNoRecentSlot() {
        final int search = 12;
        final long now = T0 + 60 * DAY;
        UtubotSidebarUsage usage = new UtubotSidebarUsage();
        List<Integer> order = Arrays.asList(HOME, SHORTS, SUBS, HISTORY, SETTINGS, search);
        usage.hiddenIds(order, none(), 14, T0);
        usage.recordUse(HISTORY, now - 40 * DAY);
        usage.recordUse(SUBS, now - 20 * DAY);
        usage.recordUse(SHORTS, now - 1 * DAY);
        usage.recordUse(HOME, now - 1 * DAY + 1);
        usage.recordUse(SETTINGS, now - 2);
        usage.recordUse(search, now - 1);

        Set<Integer> hidden = usage.hiddenIds(order, set(SETTINGS, search), 14, now);

        assertFalse("Subscriptions is one of the three recent sections", hidden.contains(SUBS));
        assertTrue("History, older and past the limit, is hidden", hidden.contains(HISTORY));
        assertFalse(hidden.contains(HOME));
        assertFalse(hidden.contains(SHORTS));
        assertFalse(hidden.contains(SETTINGS));
        assertFalse(hidden.contains(search));
    }

    @Test
    public void usedHiddenItemReturnsUntilItsPeriodPasses() {
        UtubotSidebarUsage usage = usedAtT0(ORDER);

        assertTrue(usage.hiddenIds(ORDER, none(), 14, T0 + 20 * DAY).contains(HISTORY));

        usage.recordUse(HISTORY, T0 + 20 * DAY);

        assertFalse(usage.hiddenIds(ORDER, none(), 14, T0 + 30 * DAY).contains(HISTORY));
    }

    @Test
    public void offHidesNothing() {
        UtubotSidebarUsage usage = usedAtT0(ORDER);

        assertTrue(usage.hiddenIds(ORDER, none(), 0, T0 + 1000 * DAY).isEmpty());
    }

    @Test
    public void lateSeenSectionCountsFromItsFirstSight() {
        UtubotSidebarUsage usage = new UtubotSidebarUsage();
        List<Integer> before = Arrays.asList(HOME, SHORTS, SUBS, HISTORY, NOTIFICATIONS, PLAYLISTS, SETTINGS);
        usage.hiddenIds(before, none(), 14, T0);
        for (int id : before) {
            usage.recordUse(id, T0);
        }

        usage.hiddenIds(ORDER, none(), 14, T0 + 20 * DAY); // LATER is first seen now
        usage.recordUse(HOME, T0 + 20 * DAY + 1);
        usage.recordUse(SHORTS, T0 + 20 * DAY + 2);
        usage.recordUse(SUBS, T0 + 20 * DAY + 3);

        assertFalse(usage.hiddenIds(ORDER, none(), 14, T0 + 20 * DAY).contains(LATER));
        assertTrue(usage.hiddenIds(ORDER, none(), 14, T0 + 36 * DAY).contains(LATER));
    }

    @Test
    public void firstSeenIsKeptAcrossUses() {
        UtubotSidebarUsage usage = new UtubotSidebarUsage();
        usage.markSeen(HOME, T0);
        usage.recordUse(HOME, T0 + 5);
        usage.markSeen(HOME, T0 + 9);

        assertEquals(T0, usage.getUsage(HOME).firstSeenMs);
        assertEquals(T0 + 5, usage.getUsage(HOME).lastUsedMs);
        assertEquals(1, usage.getUsage(HOME).count);
    }

    @Test
    public void entriesCollapsedShowMoreAndHideTheHidden() {
        Set<Integer> hidden = set(SHORTS, LATER);

        assertEquals(Arrays.asList(HOME, SUBS, HISTORY, NOTIFICATIONS, PLAYLISTS, SETTINGS, UtubotSidebarUsage.MORE_ID),
                UtubotSidebarUsage.entries(ORDER, hidden, false));
    }

    @Test
    public void entriesExpandedShowAllInOrderAndLess() {
        Set<Integer> hidden = set(SHORTS, LATER);

        assertEquals(Arrays.asList(HOME, SHORTS, SUBS, HISTORY, LATER, NOTIFICATIONS, PLAYLISTS, SETTINGS, UtubotSidebarUsage.LESS_ID),
                UtubotSidebarUsage.entries(ORDER, hidden, true));
    }

    @Test
    public void entriesWithNothingHiddenHaveNoMoreItem() {
        assertEquals(ORDER, UtubotSidebarUsage.entries(ORDER, none(), false));
        assertEquals(ORDER, UtubotSidebarUsage.entries(ORDER, none(), true));
    }

    @Test
    public void entriesExpandedWithNothingHiddenIsStillAllOfThem() {
        assertFalse(UtubotSidebarUsage.entries(ORDER, none(), true).contains(UtubotSidebarUsage.LESS_ID));
    }

    @Test
    public void expansionTogglesAndCollapsesOnce() {
        UtubotSidebarExpansion expansion = new UtubotSidebarExpansion();

        assertFalse(expansion.collapse());
        assertTrue(expansion.toggle());
        assertTrue(expansion.isExpanded());
        assertTrue(expansion.collapse());
        assertFalse(expansion.isExpanded());
        assertFalse(expansion.collapse());
        expansion.toggle();
        expansion.toggle();
        assertFalse(expansion.isExpanded());
    }

    @Test
    public void usageRoundTripsAndSkipsBrokenLines() {
        UtubotSidebarUsage usage = new UtubotSidebarUsage();
        usage.recordUse(HOME, T0);
        usage.recordUse(HOME, T0 + 5);

        UtubotSidebarUsage parsed = UtubotSidebarUsage.parse(usage.serialize() + "bad\n7,x,1,2\n");

        assertEquals(2, parsed.getUsage(HOME).count);
        assertEquals(T0 + 5, parsed.getUsage(HOME).lastUsedMs);
        assertEquals(T0, parsed.getUsage(HOME).firstSeenMs);
        assertNull(parsed.getUsage(7));
    }

    @Test
    public void choicesAreTheSettingValues() {
        assertTrue(UtubotSidebarUsage.isChoice(0));
        assertTrue(UtubotSidebarUsage.isChoice(1));
        assertTrue(UtubotSidebarUsage.isChoice(2));
        assertTrue(UtubotSidebarUsage.isChoice(3));
        assertTrue(UtubotSidebarUsage.isChoice(7));
        assertTrue(UtubotSidebarUsage.isChoice(14));
        assertFalse(UtubotSidebarUsage.isChoice(10));
    }

    /**
     * Settings used the most recently, Search never: neither takes a recent slot, so the three most recent other sections (HOME,
     * SHORTS, SUBS at distinct times) stay and HISTORY, used long ago, is hidden. A pinned Settings in a slot would hide SUBS.
     */
    @Test
    public void pinnedIdsDoNotTakeARecentSlot() {
        UtubotSidebarUsage usage = new UtubotSidebarUsage();
        usage.hiddenIds(ORDER, none(), 14, T0 - 60 * DAY);
        for (int id : ORDER) {
            usage.recordUse(id, T0 - 60 * DAY);
        }
        usage.recordUse(HOME, T0 - 1 * DAY);
        usage.recordUse(SHORTS, T0 - 2 * DAY);
        usage.recordUse(SUBS, T0 - 3 * DAY);
        usage.recordUse(HISTORY, T0 - 40 * DAY);
        usage.recordUse(SETTINGS, T0);

        Set<Integer> hidden = usage.hiddenIds(ORDER, set(SETTINGS), 14, T0 + 1 * DAY);

        assertFalse(hidden.contains(HOME));
        assertFalse(hidden.contains(SHORTS));
        assertFalse(hidden.contains(SUBS));
        assertTrue(hidden.contains(HISTORY));
        assertFalse(hidden.contains(SETTINGS));
    }

    @Test
    public void expansionItemsAreTheMoreAndLessIds() {
        assertTrue(UtubotSidebarUsage.isExpansionItem(UtubotSidebarUsage.MORE_ID));
        assertTrue(UtubotSidebarUsage.isExpansionItem(UtubotSidebarUsage.LESS_ID));
        assertFalse(UtubotSidebarUsage.isExpansionItem(HOME));
    }
}
