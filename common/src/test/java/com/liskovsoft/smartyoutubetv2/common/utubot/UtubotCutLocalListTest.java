package com.liskovsoft.smartyoutubetv2.common.utubot;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.CutList;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.CutPreset;

import org.junit.Test;

import java.util.Collections;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertSame;
import static org.junit.Assert.assertTrue;

/** The cut picker opens from local rows, whatever the server does */
public class UtubotCutLocalListTest {
    @Test
    public void aFilmWithNothingSavedOpensWithTheBuiltInFilmPresetsReadyToRequest() {
        CutList list = UtubotCutLocalList.initial(true, null);

        assertTrue(list.configured);
        assertEquals(3, list.presets.size());
        assertEquals("cut-highlights-5", list.presets.get(0).id);
        assertEquals("cut-skim-film", list.presets.get(1).id);
        assertEquals("cut-trailer", list.presets.get(2).id);

        for (CutPreset preset : list.presets) {
            assertTrue(preset.canRequest());
        }
    }

    @Test
    public void aSavedListWinsOverTheBuiltInOnes() {
        CutList saved = new CutList();
        saved.configured = true;
        saved.presets = Collections.emptyList();

        assertSame(saved, UtubotCutLocalList.initial(true, saved));
    }

    @Test
    public void aSavedListThatIsNotConfiguredIsNotShown() {
        CutList saved = new CutList();
        saved.configured = false;

        assertTrue(UtubotCutLocalList.initial(false, saved).configured);
        assertEquals("cut-no-filler", UtubotCutLocalList.initial(false, saved).presets.get(0).id);
    }
}
