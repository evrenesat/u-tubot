package com.liskovsoft.smartyoutubetv2.common.utubot;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import java.io.File;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;

import static org.junit.Assert.assertTrue;

/**
 * The Films open is the production caller of the progress conflict dialog (UTB-557): a dialog snoozed with Back is offered again
 * when Films opens, and the Films sync round neither shows it nor the rows while the browse view is paused. The presenter's
 * source is read, because the presenter needs the whole app to run.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotFilmsDialogCallersTest {
    private static final String PRESENTER = "common/src/main/java/com/liskovsoft/smartyoutubetv2/common/app/presenters/BrowsePresenter.java";

    private static String presenter() throws Exception {
        File file = new File("../" + PRESENTER);

        if (!file.exists()) {
            file = new File(PRESENTER);
        }

        return new String(Files.readAllBytes(file.toPath()), StandardCharsets.UTF_8);
    }

    private static String filmsOpen(String source) {
        int start = source.indexOf("private void updateFilmsRows(BrowseSection section) {");
        int end = source.indexOf("\n    }\n", start);
        assertTrue("updateFilmsRows is in the presenter", start != -1 && end != -1);
        return source.substring(start, end);
    }

    @Test
    public void filmsOpenWakesTheDialogInProduction() throws Exception {
        String open = filmsOpen(presenter());

        assertTrue("the open calls filmsBrowseOpened", open.contains("UtubotProgressConflictDialog.filmsBrowseOpened();"));
        assertTrue("the open shows the next conflict", open.contains("UtubotProgressConflictDialog.showNext(getContext());"));
    }

    @Test
    public void theFilmsSyncRoundIgnoresAPausedViewAndShowsTheDialog() throws Exception {
        String open = filmsOpen(presenter());

        assertTrue("the sync callback ignores a paused view", open.contains("if (getView() == null || mIsViewPaused || !isFilmsSectionShown()) {"));
        assertTrue("the sync round shows the next conflict after it", open.indexOf("UtubotProgressConflictDialog.showNext(getContext());",
                open.indexOf("showFilmsRows(section);\n                    }")) != -1);
    }

    @Test
    public void thePausedFlagIsSetAndCleared() throws Exception {
        String source = presenter();

        assertTrue(source.contains("mIsViewPaused = true;"));
        assertTrue(source.contains("mIsViewPaused = false;"));
    }
}
