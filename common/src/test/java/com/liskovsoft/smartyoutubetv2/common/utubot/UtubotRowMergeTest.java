package com.liskovsoft.smartyoutubetv2.common.utubot;

import org.junit.Test;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNull;

public class UtubotRowMergeTest {
    @Test
    public void newVideosGoInFrontAndShownOnesKeepTheirOrder() {
        UtubotRowMerge.Plan plan = UtubotRowMerge.plan(
                Arrays.asList("a", "b", "c", "d"),
                Arrays.asList("x", "b", "y", "a"),
                0, UtubotRowMerge.MAX_ROW_VIDEOS);

        assertEquals(Arrays.asList(0, 2), indexes(plan.fresh));
        assertEquals(4, plan.keep);
    }

    @Test
    public void aCompletelyDifferentAnswerPutsAllOfItInFront() {
        UtubotRowMerge.Plan plan = UtubotRowMerge.plan(
                Arrays.asList("a", "b"),
                Arrays.asList("x", "y", "z"),
                0, UtubotRowMerge.MAX_ROW_VIDEOS);

        assertEquals(Arrays.asList(0, 1, 2), indexes(plan.fresh));
        assertEquals(2, plan.keep);
    }

    @Test
    public void anIdenticalAnswerGivesNoFreshAndKeepAll() {
        UtubotRowMerge.Plan plan = UtubotRowMerge.plan(
                Arrays.asList("a", "b", "c"),
                Arrays.asList("a", "b", "c"),
                0, UtubotRowMerge.MAX_ROW_VIDEOS);

        assertEquals(Arrays.asList(), indexes(plan.fresh));
        assertEquals(3, plan.keep);
    }

    @Test
    public void aKeyTwiceInTheNewListIsTakenOnce() {
        UtubotRowMerge.Plan plan = UtubotRowMerge.plan(
                Arrays.asList("a"),
                Arrays.asList("x", "x", "y"),
                0, UtubotRowMerge.MAX_ROW_VIDEOS);

        assertEquals(Arrays.asList(0, 2), indexes(plan.fresh));
        assertEquals(1, plan.keep);
    }

    @Test
    public void aNullKeyIsNotFreshWhenCardsAreShownAndFreshWhenNoneAre() {
        UtubotRowMerge.Plan shown = UtubotRowMerge.plan(
                Arrays.asList("a"),
                Arrays.asList(null, "x"),
                0, UtubotRowMerge.MAX_ROW_VIDEOS);
        assertEquals(Arrays.asList(1), indexes(shown.fresh));
        assertEquals(1, shown.keep);

        UtubotRowMerge.Plan empty = UtubotRowMerge.plan(
                Arrays.asList(),
                Arrays.asList(null, "x"),
                0, UtubotRowMerge.MAX_ROW_VIDEOS);
        assertEquals(Arrays.asList(0, 1), indexes(empty.fresh));
        assertEquals(0, empty.keep);
    }

    @Test
    public void overTheMaximumTheEndOfTheShownListIsCut() {
        UtubotRowMerge.Plan plan = UtubotRowMerge.plan(
                keys("s", 38),
                keys("n", 10),
                3, UtubotRowMerge.MAX_ROW_VIDEOS);

        assertEquals(10, plan.fresh.length);
        assertEquals(30, plan.keep);
    }

    @Test
    public void theSelectedCardAndThe12BehindItAreNeverCut() {
        UtubotRowMerge.Plan plan = UtubotRowMerge.plan(
                keys("s", 38),
                keys("n", 10),
                30, UtubotRowMerge.MAX_ROW_VIDEOS);

        assertEquals(10, plan.fresh.length);
        assertEquals(38, plan.keep);
    }

    @Test
    public void selectedMinusOneCountsAsZero() {
        UtubotRowMerge.Plan plan = UtubotRowMerge.plan(
                keys("s", 38),
                keys("n", 30),
                -1, UtubotRowMerge.MAX_ROW_VIDEOS);

        assertEquals(30, plan.fresh.length);
        assertEquals(13, plan.keep);
    }

    @Test
    public void keyPicksVideoPlaylistChannelReloadKeyInThatOrder() {
        assertEquals("v:video", UtubotRowMerge.key("video", "playlist", "channel", "reload"));
        assertEquals("p:playlist", UtubotRowMerge.key(null, "playlist", "channel", "reload"));
        assertEquals("p:playlist", UtubotRowMerge.key("", "playlist", "channel", "reload"));
        assertEquals("c:channel", UtubotRowMerge.key(null, null, "channel", "reload"));
        assertEquals("r:reload", UtubotRowMerge.key(null, null, null, "reload"));
        assertNull(UtubotRowMerge.key(null, null, null, null));
        assertNull(UtubotRowMerge.key("", "", "", ""));
    }

    private static List<String> keys(String prefix, int count) {
        List<String> keys = new ArrayList<>();

        for (int i = 0; i < count; i++) {
            keys.add(prefix + i);
        }

        return keys;
    }

    private static List<Integer> indexes(int[] fresh) {
        List<Integer> indexes = new ArrayList<>();

        for (int index : fresh) {
            indexes.add(index);
        }

        return indexes;
    }
}
