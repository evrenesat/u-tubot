package com.liskovsoft.smartyoutubetv2.common.utubot;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.ShelfList;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.ShelfState;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.ShelfVideo;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotShelfParserTest {
    private static final String WAITING = "{\"video_id\":\"dQw4w9WgXcQ\",\"title\":\"A video\"," +
            "\"thumbnail\":\"https://i.ytimg.com/vi/dQw4w9WgXcQ/mqdefault.jpg\",\"duration_s\":240," +
            "\"state\":\"waiting\",\"progress\":0,\"summary\":false,\"captions\":false,\"cuts\":false," +
            "\"research\":false,\"updated_at\":1763900000.0}";
    private static final String PROCESSING = "{\"video_id\":\"abcdefghijk\",\"title\":null,\"thumbnail\":null," +
            "\"duration_s\":null,\"state\":\"processing\",\"progress\":0.4,\"summary\":false,\"captions\":false," +
            "\"cuts\":false,\"research\":false,\"updated_at\":1763899000.0}";
    private static final String READY = "{\"video_id\":\"zyxwvutsrqp\",\"title\":\"Ready video\",\"thumbnail\":\"t\"," +
            "\"duration_s\":302,\"state\":\"ready\",\"progress\":1.0,\"summary\":true,\"captions\":true," +
            "\"cuts\":true,\"research\":true,\"updated_at\":1763898000.0}";
    private static final String SHELF = "{\"groups\":[" +
            "{\"state\":\"waiting\",\"videos\":[" + WAITING + "]}," +
            "{\"state\":\"processing\",\"videos\":[" + PROCESSING + "]}," +
            "{\"state\":\"ready\",\"videos\":[" + READY + "]}]}";

    @Test
    public void parsesEveryGroupAndVideoInOrder() throws Exception {
        ShelfList list = UtubotParser.parseShelf(SHELF);

        assertEquals(3, list.groups.size());
        assertEquals(ShelfState.WAITING, list.groups.get(0).state);
        assertEquals(ShelfState.PROCESSING, list.groups.get(1).state);
        assertEquals(ShelfState.READY, list.groups.get(2).state);

        ShelfVideo waiting = list.groups.get(0).videos.get(0);
        assertEquals("dQw4w9WgXcQ", waiting.videoId);
        assertEquals("A video", waiting.title);
        assertEquals("https://i.ytimg.com/vi/dQw4w9WgXcQ/mqdefault.jpg", waiting.thumbnail);
        assertEquals(240, waiting.durationS);
        assertEquals(ShelfState.WAITING, waiting.state);
        assertEquals(0.0, waiting.progress, 0.0);
        assertFalse(waiting.summary);
        assertFalse(waiting.captions);
        assertFalse(waiting.cuts);
        assertFalse(waiting.research);
        assertEquals(1763900000.0, waiting.updatedAt, 0.0);

        ShelfVideo processing = list.groups.get(1).videos.get(0);
        assertNull(processing.title);
        assertNull(processing.thumbnail);
        assertEquals(UtubotModels.UNKNOWN, processing.durationS);
        assertEquals(0.4, processing.progress, 0.0);

        ShelfVideo ready = list.groups.get(2).videos.get(0);
        assertEquals("Ready video", ready.title);
        assertEquals(302, ready.durationS);
        assertEquals(1.0, ready.progress, 0.0);
        assertTrue(ready.summary);
        assertTrue(ready.captions);
        assertTrue(ready.cuts);
        assertTrue(ready.research);
        assertTrue(ready.isReady());
    }

    @Test
    public void aMissingShelfHasNoGroups() throws Exception {
        assertTrue(UtubotParser.parseShelf("{}").groups.isEmpty());
        assertTrue(UtubotParser.parseShelf("{\"groups\":[]}").groups.isEmpty());
    }

    @Test
    public void aVideoWithoutAStateTakesItsGroupsState() throws Exception {
        ShelfList list = UtubotParser.parseShelf("{\"groups\":[{\"state\":\"processing\",\"videos\":[" +
                "{\"video_id\":\"a\"}]}]}");

        assertEquals(ShelfState.PROCESSING, list.groups.get(0).videos.get(0).state);
    }

    @Test
    public void videosWithoutAVideoIdAreSkipped() throws Exception {
        ShelfList list = UtubotParser.parseShelf("{\"groups\":[{\"state\":\"waiting\",\"videos\":[" +
                "{\"title\":\"no id\"},{\"video_id\":\"a\"}]}]}");

        assertEquals(1, list.groups.get(0).videos.size());
        assertEquals("a", list.groups.get(0).videos.get(0).videoId);
    }

    @Test
    public void missingFieldsKeepTheirDefaults() throws Exception {
        ShelfVideo video = UtubotParser.parseShelf("{\"groups\":[{\"state\":\"ready\",\"videos\":[" +
                "{\"video_id\":\"a\"}]}]}").groups.get(0).videos.get(0);

        assertEquals(ShelfState.READY, video.state);
        assertNull(video.title);
        assertNull(video.thumbnail);
        assertEquals(UtubotModels.UNKNOWN, video.durationS);
        assertEquals(0.0, video.progress, 0.0);
        assertFalse(video.summary);
        assertFalse(video.captions);
        assertFalse(video.cuts);
        assertFalse(video.research);
        assertEquals(0.0, video.updatedAt, 0.0);
    }
}
