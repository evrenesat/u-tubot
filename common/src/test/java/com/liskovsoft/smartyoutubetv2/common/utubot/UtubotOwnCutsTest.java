package com.liskovsoft.smartyoutubetv2.common.utubot;

import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.OptionCategory;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.OptionItem;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.BuildResult;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.OwnCut;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.OwnCuts;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import java.util.Arrays;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertTrue;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotOwnCutsTest {
    private static final String BODY = "{\"cuts\":["
            + "{\"key\":\"k1\",\"name\":\"Keep only the funny scenes...\",\"prompt\":\"Keep only the funny scenes with the dog\","
            + "\"state\":\"ready\",\"request_id\":\"r1\",\"video_id\":\"v\",\"titles\":2,\"kept_s\":750.5,\"parts\":2,"
            + "\"cut\":{\"video_id\":\"v\",\"duration_ms\":6720000,\"kept_ms\":750500,\"parts\":[{\"label\":\"Dog\",\"start_ms\":0,\"end_ms\":1000}]}},"
            + "{\"key\":\"k2\",\"name\":\"Only the final chase\",\"prompt\":\"Only the final chase\",\"state\":\"building\",\"request_id\":\"r2\"},"
            + "{\"key\":\"k3\",\"name\":\"Failed one\",\"prompt\":\"x\",\"state\":\"failed\",\"error\":\"nope\"}],"
            + "\"elsewhere\":[{\"key\":\"k4\",\"name\":\"From elsewhere\",\"prompt\":\"y\",\"state\":\"none\",\"title\":\"Other film\"}]}";

    @Test
    public void severalDescribedCutsAreListedSideBySide() throws Exception {
        OwnCuts cuts = UtubotParser.parseOwnCuts(BODY);

        assertEquals(3, cuts.cuts.size());
        OwnCut first = cuts.cuts.get(0);
        assertEquals("k1", first.key);
        assertTrue(first.isReady());
        assertEquals(750.5, first.keptS, 0.01);
        assertEquals(2, first.parts);
        assertEquals(2, first.titles);
        assertNotNull(first.cut);
        assertEquals(1, first.cut.parts.size());
        assertTrue(cuts.cuts.get(1).isBuilding());
        assertEquals("nope", cuts.cuts.get(2).error);
    }

    @Test
    public void buildableAreTheFailedAndTheOnesFromOtherTitles() throws Exception {
        OwnCuts cuts = UtubotParser.parseOwnCuts(BODY);

        List<OwnCut> buildable = cuts.buildable();

        assertEquals(2, buildable.size());
        assertEquals("k3", buildable.get(0).key);
        assertEquals("k4", buildable.get(1).key);
        assertFalse(cuts.isEmpty());
    }

    @Test
    public void tickedRowsAreTheKeysBuildSelectedSends() throws Exception {
        OwnCuts cuts = UtubotParser.parseOwnCuts(BODY);
        List<OptionItem> items = UtubotOwnCutsMenu.buildItems(RuntimeEnvironment.application, cuts.buildable());

        assertTrue(UtubotOwnCutsMenu.selectedKeys(items).isEmpty());

        items.get(1).onSelect(true);
        items.get(0).onSelect(true);

        assertEquals(Arrays.asList("k3", "k4"), UtubotOwnCutsMenu.selectedKeys(items));

        items.get(0).onSelect(false);

        assertEquals(Arrays.asList("k4"), UtubotOwnCutsMenu.selectedKeys(items));
    }

    @Test
    public void buildAnswerCountsQueuedAndRefused() throws Exception {
        BuildResult result = UtubotParser.parseOwnCutsBuild("{\"results\":["
                + "{\"key\":\"a\",\"request_id\":\"r1\",\"state\":\"building\"},"
                + "{\"key\":\"b\",\"request_id\":\"r2\",\"state\":\"building\"},"
                + "{\"key\":\"c\",\"error\":\"You already have 4 cuts waiting\"}]}");

        assertEquals(2, result.queued);
        assertEquals(1, result.refused);
        assertEquals("You already have 4 cuts waiting", result.firstError);
        assertEquals(Arrays.asList("r1", "r2"), result.requestIds);
    }

    @Test
    public void readyRowSaysOnePartInTheSingular() throws Exception {
        OwnCut one = UtubotParser.parseOwnCuts("{\"cuts\":[{\"key\":\"k\",\"name\":\"n\",\"state\":\"ready\",\"parts\":1,"
                + "\"cut\":{\"video_id\":\"v\",\"duration_ms\":60000,\"kept_ms\":30000,\"parts\":[]}}]}").cuts.get(0);
        OwnCut two = UtubotParser.parseOwnCuts("{\"cuts\":[{\"key\":\"k\",\"name\":\"n\",\"state\":\"ready\",\"parts\":2,"
                + "\"cut\":{\"video_id\":\"v\",\"duration_ms\":60000,\"kept_ms\":30000,\"parts\":[]}}]}").cuts.get(0);

        assertTrue(UtubotOwnCutsMenu.rowState(RuntimeEnvironment.application, null, one).endsWith(", 1 part"));
        assertTrue(UtubotOwnCutsMenu.rowState(RuntimeEnvironment.application, null, two).endsWith(", 2 parts"));
    }

    @Test
    public void eachCutHasOneRowAndNoPartsListInTheList() throws Exception {
        OwnCuts cuts = UtubotParser.parseOwnCuts(BODY);

        List<OptionCategory> categories = UtubotOwnCutsMenu.listCategories(RuntimeEnvironment.application, null, null, "watched", cuts);

        int stringLists = 0;
        int buttons = 0;
        for (OptionCategory category : categories) {
            if (category.type == OptionCategory.TYPE_STRING_LIST) {
                stringLists++;
            }
            if (category.type == OptionCategory.TYPE_SINGLE_BUTTON) {
                buttons++;
            }
        }

        assertEquals(0, stringLists);
        // "New described cut", three cut rows and "Build selected"
        assertEquals(5, buttons);
    }

    @Test
    public void renameSendsTheTrimmedNameAndEmptyMeansAutoName() throws Exception {
        assertEquals("Chase", UtubotOwnCutsMenu.renamedTo("  Chase  "));
        assertEquals("", UtubotOwnCutsMenu.renamedTo("   "));
    }

    @Test
    public void emptyAnswerIsAnEmptyList() throws Exception {
        assertTrue(UtubotParser.parseOwnCuts("{\"cuts\":[],\"elsewhere\":[]}").isEmpty());
    }
}
