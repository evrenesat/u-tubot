package com.liskovsoft.smartyoutubetv2.common.exoplayer.selector;

import android.util.Pair;

import com.google.android.exoplayer2.C;
import com.google.android.exoplayer2.Format;
import com.google.android.exoplayer2.RendererCapabilities;
import com.google.android.exoplayer2.source.TrackGroupArray;
import com.google.android.exoplayer2.trackselection.DefaultTrackSelector;
import com.google.android.exoplayer2.trackselection.DefaultTrackSelector.Parameters;
import com.google.android.exoplayer2.trackselection.TrackSelection;
import com.google.android.exoplayer2.trackselection.TrackSelection.Definition;
import com.google.android.exoplayer2.trackselection.TrackSelectionArray;
import com.google.android.exoplayer2.util.MimeTypes;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.selector.AudioTrackRoles.Role;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.selector.track.MediaTrack;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.versions.selector.RestoreTrackSelector;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotPlayerLog;

import org.junit.After;
import org.junit.Rule;
import org.junit.Test;
import org.junit.rules.TemporaryFolder;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import java.util.Collections;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

/**
 * A commentary in a film file must not be the track that plays, and the picker must be able to leave it: the tracks are read from real
 * MKV files by the player's Matroska reader.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class AudioTrackRolesTest {
    @Rule
    public TemporaryFolder mFolder = new TemporaryFolder();

    @After
    public void tearDown() {
        UtubotPlayerLog.useForTesting(null);
    }

    // Classification

    @Test
    public void matroskaFlagsAndNameReachTheFormat() throws Exception {
        List<Format> formats = FilmAudioFixtures.audioFormats(FilmAudioFixtures.MAIN_THEN_COMMENTARY);

        assertEquals(2, formats.size());
        assertEquals("Main audio 5.1", formats.get(0).label);
        assertEquals(6, formats.get(0).channelCount);
        assertEquals(0, formats.get(0).selectionFlags & C.SELECTION_FLAG_DEFAULT);
        assertEquals("Commentary", formats.get(1).label);
        assertEquals(2, formats.get(1).channelCount);
        assertEquals(C.SELECTION_FLAG_DEFAULT, formats.get(1).selectionFlags & C.SELECTION_FLAG_DEFAULT);
        assertEquals(C.ROLE_FLAG_COMMENTARY, formats.get(1).roleFlags & C.ROLE_FLAG_COMMENTARY);
    }

    @Test
    public void roleComesFromTheFlagOrTheTitle() throws Exception {
        List<Format> flagged = FilmAudioFixtures.audioFormats(FilmAudioFixtures.MAIN_THEN_COMMENTARY);
        List<Format> titled = FilmAudioFixtures.audioFormats(FilmAudioFixtures.TITLE_ONLY_COMMENTARY);

        assertEquals(Role.MAIN, AudioTrackRoles.roleOf(flagged.get(0)));
        assertEquals(Role.COMMENTARY, AudioTrackRoles.roleOf(flagged.get(1)));
        assertEquals(0, titled.get(0).roleFlags); // no role flag in this file
        assertEquals(Role.COMMENTARY, AudioTrackRoles.roleOf(titled.get(0)));
        assertEquals(Role.MAIN, AudioTrackRoles.roleOf(titled.get(1)));
    }

    @Test
    public void titlesOfCommentariesAndDescriptions() {
        for (String title : new String[]{"Commentary", "Director's Commentary", "Director", "Kommentar", "Commentaire du réalisateur",
                "Comentarios", "Cast & crew commentary", "Narration"}) {
            assertEquals(title, Role.COMMENTARY, AudioTrackRoles.roleOf(titled(title)));
        }

        for (String title : new String[]{"Audio Description", "English AD", "AD", "Descriptive Video", "Audiodeskription (Beschreibung)"}) {
            assertEquals(title, Role.DESCRIPTION, AudioTrackRoles.roleOf(titled(title)));
        }

        for (String title : new String[]{null, "", "English 5.1", "DTS-HD MA 7.1", "Dolby Digital 5.1", "Director's Cut 5.1", "Madrid",
                "Dad", "Original"}) {
            assertEquals(String.valueOf(title), Role.MAIN, AudioTrackRoles.roleOf(titled(title)));
        }
    }

    @Test
    public void roleFlagsWinOverAnInnocentTitle() {
        assertEquals(Role.DESCRIPTION, AudioTrackRoles.roleOf(audio("2", "English", 2, 0, C.ROLE_FLAG_DESCRIBES_VIDEO)));
        assertEquals(Role.COMMENTARY, AudioTrackRoles.roleOf(audio("2", "English 2.0", 2, 0, C.ROLE_FLAG_COMMENTARY)));
    }

    @Test
    public void theChipIsLeftOutWhenTheTitleSaysIt() {
        assertEquals("", AudioTrackRoles.roleMark(titled("Commentary")));
        assertEquals("Commentary", AudioTrackRoles.roleMark(audio("2", "Cast", 2, 0, C.ROLE_FLAG_COMMENTARY)));
        assertEquals("Description", AudioTrackRoles.roleMark(audio("2", null, 2, 0, C.ROLE_FLAG_DESCRIBES_VIDEO)));
        assertEquals("", AudioTrackRoles.roleMark(titled("English 5.1")));
    }

    // Default selection

    @Test
    public void stockRankingTakesTheDefaultFlaggedCommentary() throws Exception {
        // Why the film started with the commentary: ExoPlayer ranks the default flag before the number of channels
        for (String file : new String[]{FilmAudioFixtures.MAIN_THEN_COMMENTARY, FilmAudioFixtures.COMMENTARY_FIRST,
                FilmAudioFixtures.TITLE_ONLY_COMMENTARY}) {
            TrackGroupArray groups = FilmAudioFixtures.audioGroups(file);
            Format picked = pickedFormat(new StockSelector().select(groups, handled(groups)), groups);

            assertEquals(file, Role.COMMENTARY, AudioTrackRoles.roleOf(picked));
        }
    }

    @Test
    public void defaultPickIsTheProgrammeTrackWhateverTheOrderAndFlags() throws Exception {
        for (String file : new String[]{FilmAudioFixtures.MAIN_THEN_COMMENTARY, FilmAudioFixtures.COMMENTARY_FIRST,
                FilmAudioFixtures.TITLE_ONLY_COMMENTARY}) {
            TrackGroupArray groups = FilmAudioFixtures.audioGroups(file);
            Format picked = pickedFormat(new TestSelector().select(groups, handled(groups)), groups);

            assertEquals(file, Role.MAIN, AudioTrackRoles.roleOf(picked));
            assertEquals(file, 6, picked.channelCount);
        }
    }

    @Test
    public void commentaryIsTheLastResortWhenTheTvCannotPlayTheProgramme() throws Exception {
        TrackGroupArray groups = FilmAudioFixtures.audioGroups(FilmAudioFixtures.MAIN_THEN_COMMENTARY);
        int[][] supports = handled(groups);
        supports[0][0] = RendererCapabilities.FORMAT_UNSUPPORTED_TYPE; // the 5.1 track has no decoder

        Format picked = pickedFormat(new TestSelector().select(groups, supports), groups);

        assertEquals(Role.COMMENTARY, AudioTrackRoles.roleOf(picked));
    }

    @Test
    public void nothingIsLeftOutWithoutACommentary() {
        TrackGroupArray groups = new TrackGroupArray(new com.google.android.exoplayer2.source.TrackGroup(audio("1", "English", 6, 0, 0)),
                new com.google.android.exoplayer2.source.TrackGroup(audio("2", "French", 2, 0, 0)));

        assertNull(AudioTrackRoles.mainOnlySupports(groups, handled(groups)));
    }

    // Switching

    @Test
    public void pickingATrackSwitchesTheOverrideToExactlyThatTrack() throws Exception {
        TrackGroupArray groups = FilmAudioFixtures.audioGroups(FilmAudioFixtures.MAIN_THEN_COMMENTARY);
        RestoreTrackSelector selector = new RestoreTrackSelector(new com.google.android.exoplayer2.trackselection.AdaptiveTrackSelection.Factory());
        TrackSelectorManager manager = new TrackSelectorManager(RuntimeEnvironment.getApplication());
        manager.setTrackSelector(selector);
        Parameters params = selector.getParameters();
        manager.updateAudioTrackSelection(groups, params, new Definition(groups.get(0), 0)); // the default pick: the programme

        MediaTrack main = trackWithRole(manager, Role.MAIN);
        MediaTrack commentary = trackWithRole(manager, Role.COMMENTARY);
        assertEquals(main.format, manager.getSelectedTrack(TrackSelectorManager.RENDERER_INDEX_AUDIO).format);

        manager.selectTrack(commentary);
        assertEquals(1, overrideGroup(selector, groups));
        assertEquals(commentary.format, manager.getSelectedTrack(TrackSelectorManager.RENDERER_INDEX_AUDIO).format);

        manager.selectTrack(main);
        assertEquals(0, overrideGroup(selector, groups));
        assertEquals(main.format, manager.getSelectedTrack(TrackSelectorManager.RENDERER_INDEX_AUDIO).format);
    }

    @Test
    public void aSavedProgrammeFormatNeverLandsOnTheCommentary() throws Exception {
        for (String file : new String[]{FilmAudioFixtures.MAIN_THEN_COMMENTARY, FilmAudioFixtures.COMMENTARY_FIRST}) {
            TrackGroupArray groups = FilmAudioFixtures.audioGroups(file);
            RestoreTrackSelector selector = new RestoreTrackSelector(new com.google.android.exoplayer2.trackselection.AdaptiveTrackSelection.Factory());
            TrackSelectorManager manager = new TrackSelectorManager(RuntimeEnvironment.getApplication());
            manager.setTrackSelector(selector);
            manager.updateAudioTrackSelection(groups, selector.getParameters(), new Definition(groups.get(0), 0));
            MediaTrack saved = ExoFormatItem.from(FormatItem.TYPE_AUDIO, TrackSelectorManager.RENDERER_INDEX_AUDIO, "251", "ac3",
                    -1, -1, -1, "eng", false, 640_000, false, false).getTrack();
            saved.isSaved = true;

            manager.selectTrack(saved);

            assertEquals(file, Role.MAIN, AudioTrackRoles.roleOf(manager.getSelectedTrack(TrackSelectorManager.RENDERER_INDEX_AUDIO).format));
        }
    }

    @Test
    public void theListShowsTheProgrammeFirstWithTitleChannelsAndChip() throws Exception {
        TrackGroupArray groups = FilmAudioFixtures.audioGroups(FilmAudioFixtures.COMMENTARY_FIRST);
        TrackSelectorManager manager = new TrackSelectorManager(RuntimeEnvironment.getApplication());
        manager.setTrackSelector(new RestoreTrackSelector(new com.google.android.exoplayer2.trackselection.AdaptiveTrackSelection.Factory()));
        manager.updateAudioTrackSelection(groups, DefaultTrackSelector.Parameters.DEFAULT, new Definition(groups.get(1), 0));

        List<FormatItem> items = ExoFormatItem.from(manager.getAudioTracks());

        assertEquals(3, items.size()); // the "off" row, the programme, the commentary
        assertTrue(String.valueOf(items.get(1).getTitle()), items.get(1).getTitle().toString().contains("Main audio 5.1"));
        assertTrue(String.valueOf(items.get(1).getTitle()), items.get(1).getTitle().toString().contains("6ch"));
        assertTrue(String.valueOf(items.get(2).getTitle()), items.get(2).getTitle().toString().contains("Commentary"));
        assertTrue(String.valueOf(items.get(2).getTitle()), items.get(2).getTitle().toString().contains("2ch"));
    }

    // Player log

    @Test
    public void everyAudioTrackGoesToThePlayerLogWithItsFlagsAndSelection() throws Exception {
        UtubotPlayerLog.useForTesting(UtubotPlayerLog.createForTesting(mFolder.getRoot(), 16, 4096, 3));
        TrackGroupArray groups = FilmAudioFixtures.audioGroups(FilmAudioFixtures.COMMENTARY_FIRST);
        TrackSelection selected = new com.google.android.exoplayer2.trackselection.FixedTrackSelection(groups.get(0), 0);

        AudioTrackRoles.logTracks(groups, new TrackSelectionArray(selected));

        List<String> lines = UtubotPlayerLog.tail(16);
        assertEquals(2, lines.size());
        assertTrue(lines.get(0), lines.get(0).contains(AudioTrackRoles.LOG_EVENT));
        assertTrue(lines.get(0), lines.get(0).contains("title=\"Commentary\""));
        assertTrue(lines.get(0), lines.get(0).contains("lang=en"));
        assertTrue(lines.get(0), lines.get(0).contains("ch=2"));
        assertTrue(lines.get(0), lines.get(0).contains("flags=default,commentary"));
        assertTrue(lines.get(0), lines.get(0).contains("role=commentary"));
        assertTrue(lines.get(0), lines.get(0).contains("selected=true"));
        assertTrue(lines.get(1), lines.get(1).contains("title=\"Main audio 5.1\""));
        assertTrue(lines.get(1), lines.get(1).contains("ch=6"));
        assertTrue(lines.get(1), lines.get(1).contains("selected=false"));
    }

    // Helpers

    private static int overrideGroup(RestoreTrackSelector selector, TrackGroupArray groups) {
        assertTrue(selector.getParameters().hasSelectionOverride(TrackSelectorManager.RENDERER_INDEX_AUDIO, groups));
        DefaultTrackSelector.SelectionOverride override =
                selector.getParameters().getSelectionOverride(TrackSelectorManager.RENDERER_INDEX_AUDIO, groups);
        assertNotNull(override);
        return override.groupIndex;
    }

    private static MediaTrack trackWithRole(TrackSelectorManager manager, Role role) {
        for (MediaTrack track : manager.getAudioTracks()) {
            if (track.format != null && AudioTrackRoles.roleOf(track.format) == role) {
                return track;
            }
        }

        throw new AssertionError("no track with role " + role);
    }

    private static Format pickedFormat(Pair<Definition, ?> selection, TrackGroupArray groups) {
        assertNotNull(selection);
        return selection.first.group.getFormat(selection.first.tracks[0]);
    }

    private static int[][] handled(TrackGroupArray groups) {
        int[][] supports = new int[groups.length][];

        for (int g = 0; g < groups.length; g++) {
            supports[g] = new int[groups.get(g).length];
            java.util.Arrays.fill(supports[g], RendererCapabilities.FORMAT_HANDLED);
        }

        return supports;
    }

    private static Format titled(String title) {
        return audio("1", title, 2, 0, 0);
    }

    private static Format audio(String id, String title, int channels, int selectionFlags, int roleFlags) {
        Format format = Format.createAudioSampleFormat(id, MimeTypes.AUDIO_AC3, null, Format.NO_VALUE, Format.NO_VALUE, channels, 48_000,
                Collections.<byte[]>emptyList(), null, selectionFlags, "eng");
        return format.copyWithRoleFlags(roleFlags).copyWithLabel(title);
    }

    /** ExoPlayer's own default pick, to show what the file does to it */
    private static final class StockSelector extends DefaultTrackSelector {
        Pair<Definition, AudioTrackScore> select(TrackGroupArray groups, int[][] supports) throws Exception {
            return selectAudioTrack(groups, supports, 0, Parameters.DEFAULT, false);
        }
    }

    /** The app's selector without its callback: the pick made when nothing was chosen */
    private static final class TestSelector extends RestoreTrackSelector {
        TestSelector() {
            super(new com.google.android.exoplayer2.trackselection.AdaptiveTrackSelection.Factory());
        }

        Pair<Definition, AudioTrackScore> select(TrackGroupArray groups, int[][] supports) throws Exception {
            return selectAudioTrack(groups, supports, 0, Parameters.DEFAULT, false);
        }
    }
}
