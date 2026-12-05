package com.liskovsoft.smartyoutubetv2.common.utubot;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsProgress.Entry;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotProgressConflicts.Conflict;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import java.util.Arrays;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertSame;
import static org.junit.Assert.assertTrue;

/** The conflict dialog's pure rules: what Remember my choice sets, which conflict comes next, and the three answers. */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotProgressConflictsTest {
    private static final long MINUTE = 60_000;

    private static Conflict conflict(String id, long mineMs, long theirsMs) {
        Entry mine = new Entry(id, "movie", id, "Heat", "", 0, 0, mineMs, 100 * MINUTE, 2000, "Den", false, 0);
        Entry theirs = new Entry(id, "movie", id, "Heat", "", 0, 0, theirsMs, 100 * MINUTE, 1500, "Hall", false, 0);

        return new Conflict(id, mine, theirs, 1000);
    }

    @Test
    public void onlyTheFurthestAnswerRemembersAndSetsTheRuleToFurthest() {
        assertEquals(UtubotProgressConflicts.MODE_FURTHEST, UtubotProgressConflicts.rememberedRule(UtubotProgressConflicts.CHOICE_FURTHEST, true));
        assertNull(UtubotProgressConflicts.rememberedRule(UtubotProgressConflicts.CHOICE_FURTHEST, false));
    }

    @Test
    public void thisTvAndOtherNeverChangeTheRuleEvenWhenRememberIsOn() {
        assertNull(UtubotProgressConflicts.rememberedRule(UtubotProgressConflicts.CHOICE_MINE, true));
        assertNull(UtubotProgressConflicts.rememberedRule(UtubotProgressConflicts.CHOICE_THEIRS, true));
    }

    @Test
    public void theAnswersAreFurthestThisTvAndOtherWithFurthestFirst() {
        Conflict conflict = conflict("tt0120737", 40 * MINUTE, 41 * MINUTE + 20_000);
        List<UtubotProgressConflicts.Option> options = UtubotProgressConflicts.options(conflict, 2000, "Furthest", "This TV", "Other");

        assertEquals(Arrays.asList(UtubotProgressConflicts.CHOICE_FURTHEST, UtubotProgressConflicts.CHOICE_MINE,
                UtubotProgressConflicts.CHOICE_THEIRS), Arrays.asList(options.get(0).choice, options.get(1).choice, options.get(2).choice));
        assertSame(conflict.theirs, options.get(0).entry);
    }

    @Test
    public void aSnoozedConflictIsNotShownUntilItIsWoken() {
        Conflict first = conflict("tt1", 10 * MINUTE, 20 * MINUTE);
        Conflict second = conflict("tt2", 10 * MINUTE, 20 * MINUTE);
        List<Conflict> pending = Arrays.asList(first, second);

        assertSame(first, UtubotProgressConflicts.nextToShow(pending, new HashSet<String>(), false));
        assertSame(second, UtubotProgressConflicts.nextToShow(pending, new HashSet<>(Collections.singletonList("tt1")), false));
        assertNull(UtubotProgressConflicts.nextToShow(pending, new HashSet<>(Arrays.asList("tt1", "tt2")), false));
    }

    @Test
    public void nothingIsShownWhileAResolveRuns() {
        List<Conflict> pending = Collections.singletonList(conflict("tt1", 10 * MINUTE, 20 * MINUTE));

        assertNull(UtubotProgressConflicts.nextToShow(pending, new HashSet<String>(), true));
        assertSame(pending.get(0), UtubotProgressConflicts.nextToShow(pending, new HashSet<String>(), false));
    }

    @Test
    public void theDialogIsNeverShownOverThePlayerOrInTheBackground() {
        assertTrue(UtubotProgressConflictDialog.mayShow(true, false));
        assertFalse("the player flag blocks the dialog", UtubotProgressConflictDialog.mayShow(true, true));
        assertFalse("a paused or background app blocks the dialog", UtubotProgressConflictDialog.mayShow(false, false));
    }

    @Test
    public void aBackSnoozedConflictComesBackOnlyAfterWake() {
        Conflict first = conflict("tt1", 10 * MINUTE, 20 * MINUTE);
        Set<String> snoozed = new HashSet<>(Collections.singletonList(first.id));

        assertNull("Back hides it for now", UtubotProgressConflicts.nextToShow(Collections.singletonList(first), snoozed, false));
        snoozed.clear();
        assertSame("the films browse opening wakes it", first, UtubotProgressConflicts.nextToShow(Collections.singletonList(first), snoozed, false));
    }

    @Test
    public void aWatchedMarkIsTheFurthestWhateverThePositionOfTheOtherSide() {
        Entry watched = new Entry("tt1", "movie", "tt1", "Heat", "", 0, 0, 1, 1, 1000, "Den", false, 0);
        Entry parked = new Entry("tt1", "movie", "tt1", "Heat", "", 0, 0, 41 * MINUTE, 100 * MINUTE, 2000, "Hall", false, 0);

        assertSame(watched, UtubotProgressConflicts.furthest(watched, parked));
        assertSame(watched, UtubotProgressConflicts.furthest(parked, watched));
    }

    @Test
    public void aWriteIsPastAConflictWhenItIsWatchedOrAtOrBeyondBothParkedPositions() {
        Conflict conflict = conflict("tt1", 40 * MINUTE, 41 * MINUTE + 20_000);
        Entry at = new Entry("tt1", "movie", "tt1", "Heat", "", 0, 0, 41 * MINUTE + 20_000, 100 * MINUTE, 3000, "Den", false, 0);
        Entry below = new Entry("tt1", "movie", "tt1", "Heat", "", 0, 0, 41 * MINUTE, 100 * MINUTE, 3000, "Den", false, 0);
        Entry watched = new Entry("tt1", "movie", "tt1", "Heat", "", 0, 0, 1, 1, 3000, "Den", false, 0);

        assertTrue(UtubotProgressConflicts.passes(at, conflict));
        assertFalse(UtubotProgressConflicts.passes(below, conflict));
        assertTrue(UtubotProgressConflicts.passes(watched, conflict));
    }
}
