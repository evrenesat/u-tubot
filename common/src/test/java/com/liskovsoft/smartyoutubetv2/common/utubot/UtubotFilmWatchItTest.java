package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;

import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.CutList;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.CutMode;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.CutRequest;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

/**
 * Watch it on a film: the Mode row follows the mode, the progress words, and the "Play without the cut" wording.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotFilmWatchItTest {
    private static final String FILM_LIST = "{\"configured\":true,\"default_mode\":\"quick\",\"modes\":["
            + "{\"id\":\"quick\",\"label\":\"Quick\",\"default\":true,\"available\":true},"
            + "{\"id\":\"watched\",\"label\":\"Watch it \\u00b7 about 40 min\",\"default\":false,\"available\":true,\"reason\":null,\"eta_s\":2400}],"
            + "\"presets\":[{\"id\":\"cut-skim-film\",\"label\":\"Skim the film\",\"state\":\"none\","
            + "\"by_mode\":{\"quick\":{\"state\":\"none\"},\"watched\":{\"state\":\"building\",\"request_id\":\"r1\"}}}]}";

    private final Context mContext = RuntimeEnvironment.application;

    @Test
    public void aFilmOffersWatchItAsAUsableMode() throws Exception {
        CutList list = UtubotParser.parseCuts(FILM_LIST);

        assertTrue(list.mode(CutMode.WATCHED).available);
        assertEquals("Mode: Quick (default)", UtubotMenu.modeTitle(mContext, list, CutMode.QUICK));
        assertEquals("Mode: Watch it · about 40 min", UtubotMenu.modeTitle(mContext, list, CutMode.WATCHED));
    }

    @Test
    public void theBuildingRowOfTheWatchedModeIsTheWatchedOne() throws Exception {
        CutList list = UtubotParser.parseCuts(FILM_LIST);

        assertEquals("building", list.presets.get(0).forMode(CutMode.WATCHED).state);
        assertEquals("none", list.presets.get(0).forMode(CutMode.QUICK).state);
    }

    @Test
    public void theServerStageShareIsParsed() throws Exception {
        CutRequest request = UtubotParser.parseCutRequest("{\"id\":\"r1\",\"state\":\"building\",\"mode\":\"watched\","
                + "\"stage\":\"video\",\"stage_progress\":0.34}");

        assertEquals(0.34, request.stageProgress, 0.0001);
        assertEquals("Downloading the film: 34 %", UtubotMenu.progressText(mContext, request));
    }

    @Test
    public void theAnalysisSaysAnalysing() throws Exception {
        CutRequest request = UtubotParser.parseCutRequest("{\"id\":\"r1\",\"state\":\"building\",\"mode\":\"watched\","
                + "\"stage\":\"describing\",\"stage_progress\":0.6}");

        assertEquals("Analysing the picture: 60 %", UtubotMenu.progressText(mContext, request));
    }

    @Test
    public void aStageWithoutANumberHasNoProgressLine() throws Exception {
        CutRequest request = UtubotParser.parseCutRequest("{\"id\":\"r1\",\"state\":\"building\",\"stage\":\"model\"}");

        assertNull(UtubotMenu.progressText(mContext, request));
        assertFalse(request.stageProgress >= 0);
    }

    @Test
    public void theCutIsTurnedOffByPlayWithoutTheCut() {
        String text = mContext.getString(R.string.utubot_cut_watch_full);

        assertNotNull(text);
        assertEquals("Play without the cut", text);
        assertFalse(text.contains("full version"));
    }
}
