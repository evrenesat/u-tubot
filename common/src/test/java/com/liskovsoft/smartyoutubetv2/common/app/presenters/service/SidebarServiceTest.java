package com.liskovsoft.smartyoutubetv2.common.app.presenters.service;

import com.liskovsoft.mediaserviceinterfaces.data.MediaGroup;
import com.liskovsoft.sharedutils.helpers.Helpers;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.prefs.AppPrefs;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsSection;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotInboxSection;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotProcessedSection;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotResultsSection;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotSettings;
import com.liskovsoft.smartyoutubetv2.common.utils.Utils;

import org.junit.After;
import org.junit.Assume;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class SidebarServiceTest {
    @Before
    public void setUp() {
        resetSidebar();
    }

    @After
    public void tearDown() {
        Utils.sHandler.removeCallbacksAndMessages(null);
        SidebarService.resetInstanceForTesting();
        AppPrefs.instance(RuntimeEnvironment.getApplication()).setSidebarData("");
    }

    /**
     * The sidebar a new install shows today, names and order (UTB-859): the hide-by-usage feature must not change it while it is Off.
     * The u-tubot sections come after the defaults and before Settings, in the built-in flavor only.
     */
    @Test
    public void defaultSidebarEntriesAreUnchanged() {
        List<Integer> expected = new ArrayList<>(Arrays.asList(
                MediaGroup.TYPE_HOME, MediaGroup.TYPE_SHORTS, MediaGroup.TYPE_KIDS_HOME, MediaGroup.TYPE_SPORTS,
                MediaGroup.TYPE_LIVE, MediaGroup.TYPE_GAMING, MediaGroup.TYPE_NEWS, MediaGroup.TYPE_MUSIC,
                MediaGroup.TYPE_CHANNEL_UPLOADS, MediaGroup.TYPE_SUBSCRIPTIONS, MediaGroup.TYPE_HISTORY,
                MediaGroup.TYPE_WATCH_LATER, MediaGroup.TYPE_NOTIFICATIONS, MediaGroup.TYPE_USER_PLAYLISTS,
                MediaGroup.TYPE_MY_VIDEOS));

        if (UtubotSettings.isBuiltIn()) {
            expected.addAll(Arrays.asList(UtubotResultsSection.ID, UtubotFilmsSection.ID));
        }

        expected.add(MediaGroup.TYPE_SETTINGS);

        assertEquals(expected, getSectionIds());
    }

    /**
     * A new sidebar starts with Home: Notifications is after Watch later
     */
    @Test
    public void newSidebarHasNotificationsAfterWatchLater() {
        List<Integer> ids = getSectionIds();

        assertEquals(MediaGroup.TYPE_HOME, (int) ids.get(0));
        assertEquals(ids.indexOf(MediaGroup.TYPE_WATCH_LATER) + 1, ids.indexOf(MediaGroup.TYPE_NOTIFICATIONS));
    }

    /**
     * Put in order without Settings (see MainUISettingsPresenter.showSidebarOrder): the others keep theirs after them, Settings
     * last, and it's kept
     */
    @Test
    public void orderedItemsFirstOthersAfterThemSettingsLast() {
        List<Integer> before = getSectionIds();

        getService().setPinnedItemsOrder(Arrays.asList(section(MediaGroup.TYPE_SUBSCRIPTIONS), section(MediaGroup.TYPE_HISTORY)));

        List<Integer> expected = new ArrayList<>();
        expected.add(MediaGroup.TYPE_SUBSCRIPTIONS);
        expected.add(MediaGroup.TYPE_HISTORY);
        for (int id : before) {
            if (!expected.contains(id)) {
                expected.add(id);
            }
        }

        assertEquals(expected, getSectionIds());
        assertEquals(MediaGroup.TYPE_SETTINGS, (int) expected.get(expected.size() - 1));

        getService().onProfileChanged(); // read again

        assertEquals(expected, getSectionIds());
    }

    /**
     * Put in order with Settings first, and with a section that isn't in the sidebar (disabled while the order was open):
     * Settings stays last, the other isn't added
     */
    @Test
    public void settingsStaysLastAndMissingSectionNotAdded() {
        List<Integer> before = getSectionIds();

        getService().setPinnedItemsOrder(Arrays.asList(section(MediaGroup.TYPE_SETTINGS), section(MediaGroup.TYPE_PLAYBACK_QUEUE)));

        assertEquals(before, getSectionIds());
    }

    /**
     * First section isn't a section, but it's kept like one (not Home, as for a section that isn't there anymore)
     */
    @Test
    public void firstSectionBootKept() {
        getService().setBootSectionId(SidebarService.BOOT_SECTION_FIRST);
        getService().onProfileChanged(); // read again

        assertEquals(SidebarService.BOOT_SECTION_FIRST, getService().getBootSectionId());
    }

    /**
     * A sidebar saved before the section existed gains Results once; the defaults it knew stay as the user left them, so a
     * hidden or turned-off one isn't added back
     */
    @Test
    public void anOldSavedSidebarGainsTheResultsSection() {
        Assume.assumeTrue(UtubotSettings.isBuiltIn());

        saveSidebar(Arrays.asList(section(MediaGroup.TYPE_HOME), section(MediaGroup.TYPE_SUBSCRIPTIONS)), false);
        getService().onProfileChanged();

        List<Integer> ids = getSectionIds();
        assertTrue(ids.contains(UtubotResultsSection.ID));
        assertFalse(ids.contains(MediaGroup.TYPE_HISTORY));
        assertFalse(ids.contains(MediaGroup.TYPE_PLAYBACK_QUEUE));

        getService().onProfileChanged(); // read again, the known ids are saved now

        assertEquals(1, Collections.frequency(getSectionIds(), UtubotResultsSection.ID));
        assertFalse(getSectionIds().contains(MediaGroup.TYPE_HISTORY));
    }

    /**
     * A sidebar saved with Results turned off keeps it off (the known ids include it, so the migration leaves it)
     */
    @Test
    public void aSavedSidebarWithResultsDisabledKeepsItDisabled() {
        Assume.assumeTrue(UtubotSettings.isBuiltIn());

        assertTrue(getSectionIds().contains(UtubotResultsSection.ID));
        getService().enableSection(UtubotResultsSection.ID, false);
        getService().onProfileChanged(); // read again

        assertFalse(getSectionIds().contains(UtubotResultsSection.ID));
    }

    /**
     * The merge of the three sections (UTB-1083): a sidebar saved with Inbox, Later and Processed keeps the Inbox's place as the
     * one Results entry, and the two gone sections' entries are dropped; the boot section follows when it was one of them
     */
    @Test
    public void aSavedSidebarWithTheThreeSectionsMergesIntoResults() {
        Assume.assumeTrue(UtubotSettings.isBuiltIn());

        // Saved as the versions before the merge did: the boot section is one of the three, written with the items
        saveSidebarWithBoot(Arrays.asList(section(MediaGroup.TYPE_HOME), section(UtubotProcessedSection.ID),
                section(UtubotInboxSection.ID), section(MediaGroup.TYPE_SETTINGS)), UtubotProcessedSection.ID);
        getService().onProfileChanged();

        List<Integer> ids = getSectionIds();
        // The merged section is the Inbox's id (27): one entry, in the Inbox's place; the Processed entry is gone
        assertTrue(ids.contains(UtubotResultsSection.ID));
        assertFalse(ids.contains(UtubotProcessedSection.ID));
        assertEquals(1, Collections.frequency(ids, UtubotResultsSection.ID));
        assertEquals(UtubotResultsSection.ID, getService().getBootSectionId());

        getService().onProfileChanged(); // read again: the merge is saved, not repeated

        assertEquals(1, Collections.frequency(getSectionIds(), UtubotResultsSection.ID));
    }

    /**
     * A sidebar saved with the Inbox turned off keeps Results off through the merge (UTB-1083)
     */
    @Test
    public void aSavedSidebarWithTheInboxOffKeepsResultsOff() {
        Assume.assumeTrue(UtubotSettings.isBuiltIn());

        // The Inbox off: its entry is absent, the Processed entry is there (the migration adds the defaults it never knew, so
        // the saved sidebar must know the ids: written as the versions after the known-id part did)
        List<Video> items = new ArrayList<>(Arrays.asList(section(MediaGroup.TYPE_HOME),
                section(UtubotProcessedSection.ID), section(MediaGroup.TYPE_SETTINGS)));
        saveSidebarWithKnownIds(items);
        getService().onProfileChanged();

        assertFalse(getSectionIds().contains(UtubotResultsSection.ID));
    }

    /**
     * Written as the versions before the known-id part did: pinned items, boot section, Settings enabled
     */
    private static void saveSidebar(List<Video> items, boolean settingsEnabled) {
        AppPrefs.instance(RuntimeEnvironment.getApplication()).setSidebarData(
                Helpers.mergeData(Helpers.mergeList(items), MediaGroup.TYPE_HOME, settingsEnabled));
    }

    /**
     * Written as the versions before the merge did: the boot section is one of the three merged sections
     */
    private static void saveSidebarWithBoot(List<Video> items, int bootSectionId) {
        AppPrefs.instance(RuntimeEnvironment.getApplication()).setSidebarData(
                Helpers.mergeData(Helpers.mergeList(items), bootSectionId, false));
    }

    /**
     * Written as the versions after the known-id part did: the saved sidebar knows the section ids, so a section it lacks was
     * turned off, not added since
     */
    private static void saveSidebarWithKnownIds(List<Video> items) {
        AppPrefs.instance(RuntimeEnvironment.getApplication()).setSidebarData(
                Helpers.mergeData(Helpers.mergeList(items), MediaGroup.TYPE_HOME, false,
                        Helpers.mergeList(Arrays.asList(MediaGroup.TYPE_HOME, UtubotProcessedSection.ID, MediaGroup.TYPE_SETTINGS))));
    }

    private static Video section(int sectionId) {
        Video item = new Video();
        item.sectionId = sectionId;
        return item;
    }

    /**
     * A subscription group is known by its id, whatever its title (it can be renamed): out of the sidebar once unpinned
     */
    @Test
    public void groupIsPinnedByItsId() {
        getService().addPinnedItem(group("group1", "Climbing"));

        assertTrue(getService().isPinned(group("group1", "Bouldering")));
        assertFalse(getService().isPinned(group("group2", "Climbing")));

        getService().removePinnedItem(group("group1", "Climbing"));

        assertFalse(getService().isPinned(group("group1", "Climbing")));
    }

    /**
     * A pinned group by an id the group had before takes its id now (see ChannelGroupServiceWrapper.normalizeReferences), the boot
     * section with it; two of one group become one; saved
     */
    @Test
    public void pinnedGroupTakesTheGroupsIdNow() {
        getService().addPinnedItem(group("Ab12Cd34Ef56", "Music"));
        getService().addPinnedItem(group("Gh78Ij90Kl12", "Music"));
        getService().addPinnedItem(group("t-1111111111111111", "Climbing"));
        getService().setBootSectionId(group("Ab12Cd34Ef56", "Music").getId());

        int oldSectionId = group("Ab12Cd34Ef56", "Music").getId();
        Map<String, String> ids = new HashMap<>();
        ids.put("Ab12Cd34Ef56", "t-2222222222222222");
        ids.put("Gh78Ij90Kl12", "t-2222222222222222");
        Map<Integer, Integer> sectionIds = getService().normalizeGroupIds(ids::get, id -> null);

        assertEquals(group("t-2222222222222222", "Music").getId(), (int) sectionIds.get(oldSectionId));

        for (int i = 0; i < 2; i++) {
            assertEquals(Arrays.asList("t-1111111111111111", "t-2222222222222222"), getGroupIds());
            assertFalse(getService().isPinned(group("Ab12Cd34Ef56", "Music")));
            assertEquals(group("t-2222222222222222", "Music").getId(), getService().getBootSectionId());

            getService().onProfileChanged(); // read again
        }
    }

    /**
     * Sorted: where a group goes depends on its hash (see SidebarService.addPinnedItem)
     */
    /**
     * A pinned playlist kept on the device by its old random id takes the playlist's id now, as its playlist id and its channel id
     * (see BrowseService2Wrapper.getCachedPlaylists); a YouTube playlist keeps its own
     */
    @Test
    public void pinnedPlaylistTakesThePlaylistsIdNow() {
        getService().addPinnedItem(playlist("Ab12Cd34Ef56", "Climbing"));
        getService().addPinnedItem(playlist("PLyoutubeplaylist", "Music"));
        int oldSectionId = playlist("Ab12Cd34Ef56", "Climbing").getId();

        Map<String, String> ids = new HashMap<>();
        ids.put("Ab12Cd34Ef56", "p-3333333333333333");
        ids.put("PLyoutubeplaylist", "PLyoutubeplaylist");
        Map<Integer, Integer> sectionIds = getService().normalizeGroupIds(id -> null, ids::get);

        assertEquals(Collections.singletonMap(oldSectionId, playlist("p-3333333333333333", "Climbing").getId()), sectionIds);
        assertTrue(getService().isPinned(playlist("p-3333333333333333", "Climbing")));
        assertTrue(getService().isPinned(playlist("PLyoutubeplaylist", "Music")));
        assertFalse(getService().isPinned(playlist("Ab12Cd34Ef56", "Climbing")));

        for (Video item : getService().getPinnedItems()) {
            if ("p-3333333333333333".equals(item.playlistId)) {
                assertEquals("p-3333333333333333", item.channelId);
            }
        }
    }

    private static Video playlist(String playlistId, String title) {
        Video item = new Video();
        item.playlistId = playlistId;
        item.channelId = playlistId;
        item.title = title;
        return item;
    }

    private static List<String> getGroupIds() {
        List<String> result = new ArrayList<>();

        for (Video item : getService().getPinnedItems()) {
            if (item.channelGroupId != null) {
                result.add(item.channelGroupId);
            }
        }

        Collections.sort(result);
        return result;
    }

    private static Video group(String channelGroupId, String title) {
        Video item = new Video();
        item.channelGroupId = channelGroupId;
        item.title = title;
        return item;
    }

    private static List<Integer> getSectionIds() {
        List<Integer> result = new ArrayList<>();

        for (Video item : getService().getPinnedItems()) {
            result.add(item.sectionId);
        }

        return result;
    }

    /**
     * A new sidebar (see SidebarService.initPinnedItems)
     */
    private static void resetSidebar() {
        AppPrefs.instance(RuntimeEnvironment.getApplication()).setSidebarData(""); // not null: it isn't written, the old data stays
        getService().onProfileChanged();
    }

    private static SidebarService getService() {
        return SidebarService.instance(RuntimeEnvironment.getApplication());
    }
}
