package com.liskovsoft.smartyoutubetv2.common.utubot;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

/**
 * A model picked on the cut picker asks for a build when the preset's ready cut came from another model.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotMenuModelPickTest {
    @Test
    public void aPickOfAnotherModelBuildsAgain() {
        assertTrue(UtubotMenu.asksOtherModel("cloud", "local"));
    }

    @Test
    public void aPickOfTheCutsModelAppliesTheStoredCut() {
        assertFalse(UtubotMenu.asksOtherModel("local", "local"));
    }

    @Test
    public void noPickAppliesTheStoredCut() {
        assertFalse(UtubotMenu.asksOtherModel(null, "local"));
    }

    @Test
    public void aCutWithoutAModelIsNeverBuiltAgain() {
        assertFalse(UtubotMenu.asksOtherModel("cloud", null));
    }
}
