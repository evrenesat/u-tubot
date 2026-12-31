package com.liskovsoft.smartyoutubetv2.tv.adapter;

import android.app.Application;

import androidx.leanback.widget.ObjectAdapter;
import androidx.leanback.widget.Presenter;
import androidx.leanback.widget.PresenterSelector;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.VideoGroup;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotRowMerge;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.ConscryptMode;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertSame;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28, application = Application.class)
// The app's Conscrypt has no native library here, and no TLS is used
@ConscryptMode(ConscryptMode.Mode.OFF)
public class VideoGroupObjectAdapterMergeTest {
    private static final PresenterSelector NO_PRESENTER = new PresenterSelector() {
        @Override
        public Presenter getPresenter(Object item) {
            return null;
        }
    };

    private static Video video(String id) {
        Video video = new Video();
        video.videoId = id;
        return video;
    }

    private static VideoGroup group(int id, int position, String... videoIds) {
        List<Video> videos = new ArrayList<>();
        for (String videoId : videoIds) {
            videos.add(video(videoId));
        }
        VideoGroup group = VideoGroup.from(videos, null, position);
        group.setId(id);
        group.setTitle("g" + id);
        return group;
    }

    private static class RecordingObserver extends ObjectAdapter.DataObserver {
        final List<String> events = new ArrayList<>();

        @Override
        public void onChanged() {
            events.add("changed");
        }

        @Override
        public void onItemRangeChanged(int positionStart, int itemCount) {
            events.add("chg" + positionStart + ":" + itemCount);
        }

        @Override
        public void onItemRangeChanged(int positionStart, int itemCount, Object payload) {
            events.add("chg" + positionStart + ":" + itemCount);
        }

        @Override
        public void onItemRangeInserted(int positionStart, int itemCount) {
            events.add("ins" + positionStart + ":" + itemCount);
        }

        @Override
        public void onItemRangeRemoved(int positionStart, int itemCount) {
            events.add("rem" + positionStart + ":" + itemCount);
        }

        @Override
        public void onItemMoved(int fromPosition, int toPosition) {
            events.add("mov" + fromPosition + ":" + toPosition);
        }
    }

    @Test
    public void newVideosGoInFrontAndShownOnesKeepTheirOrder() {
        VideoGroupObjectAdapter adapter = new VideoGroupObjectAdapter(group(1, -1, "a", "b", "c", "d"), NO_PRESENTER);
        Video d = (Video) adapter.get(3);
        RecordingObserver observer = new RecordingObserver();
        adapter.registerObserver(observer);

        int fresh = adapter.merge(group(2, -1, "x", "b", "y"), 0, UtubotRowMerge.MAX_ROW_VIDEOS, true);

        assertEquals(2, fresh);
        assertEquals(Arrays.asList("x", "y", "a", "b", "c", "d"), ids(adapter.getAll()));
        assertEquals(Arrays.asList("ins0:2"), observer.events);
        assertSame(d, adapter.get(5));
        assertEquals(1, adapter.getAllGroups().size());
        assertEquals(adapter.getAll(), adapter.getAllGroups().get(0).getVideos());
    }

    @Test
    public void aRowNobodyIsInShowsTheNewVideosFromItsStart() {
        VideoGroupObjectAdapter adapter = new VideoGroupObjectAdapter(group(1, -1, "a", "b", "c", "d"), NO_PRESENTER);
        RecordingObserver observer = new RecordingObserver();
        adapter.registerObserver(observer);

        int fresh = adapter.merge(group(2, -1, "x", "b", "y"), 0, UtubotRowMerge.MAX_ROW_VIDEOS, false);

        assertEquals(2, fresh);
        assertEquals(Arrays.asList("changed"), observer.events);
        assertEquals(Arrays.asList("x", "y", "a", "b", "c", "d"), ids(adapter.getAll()));
    }

    @Test
    public void anIdenticalAnswerNotifiesNothing() {
        VideoGroupObjectAdapter adapter = new VideoGroupObjectAdapter(group(1, -1, "a", "b", "c", "d"), NO_PRESENTER);
        RecordingObserver observer = new RecordingObserver();
        adapter.registerObserver(observer);

        int fresh = adapter.merge(group(2, -1, "a", "b", "c", "d"), 0, UtubotRowMerge.MAX_ROW_VIDEOS, true);

        assertEquals(0, fresh);
        assertEquals(Arrays.asList(), observer.events);
        assertEquals(Arrays.asList("a", "b", "c", "d"), ids(adapter.getAll()));
    }

    @Test
    public void aMergeOverTheMaximumRemovesFromTheEndBeforeItInserts() {
        String[] shownIds = new String[38];
        for (int i = 0; i < shownIds.length; i++) {
            shownIds[i] = "s" + i;
        }
        String[] freshIds = new String[10];
        for (int i = 0; i < freshIds.length; i++) {
            freshIds[i] = "n" + i;
        }

        VideoGroupObjectAdapter adapter = new VideoGroupObjectAdapter(group(1, -1, shownIds), NO_PRESENTER);
        RecordingObserver observer = new RecordingObserver();
        adapter.registerObserver(observer);

        int fresh = adapter.merge(group(2, -1, freshIds), 3, UtubotRowMerge.MAX_ROW_VIDEOS, true);

        assertEquals(10, fresh);
        assertEquals(Arrays.asList("rem30:8", "ins0:10"), observer.events);
        assertEquals(40, adapter.size());
        List<String> expected = new ArrayList<>(Arrays.asList(freshIds));
        expected.addAll(Arrays.asList(shownIds).subList(0, 30));
        assertEquals(expected, ids(adapter.getAll()));
    }

    @Test
    public void aNullGroupReturnsZeroAndLeavesTheAdapterAlone() {
        VideoGroupObjectAdapter adapter = new VideoGroupObjectAdapter(group(1, -1, "a", "b"), NO_PRESENTER);
        RecordingObserver observer = new RecordingObserver();
        adapter.registerObserver(observer);

        assertEquals(0, adapter.merge(null, 0, UtubotRowMerge.MAX_ROW_VIDEOS, true));

        assertEquals(Arrays.asList("a", "b"), ids(adapter.getAll()));
        assertEquals(Arrays.asList(), observer.events);
    }

    @Test
    public void aNullVideosGroupReturnsZeroAndLeavesTheAdapterAlone() {
        VideoGroupObjectAdapter adapter = new VideoGroupObjectAdapter(group(1, -1, "a", "b"), NO_PRESENTER);
        RecordingObserver observer = new RecordingObserver();
        adapter.registerObserver(observer);

        VideoGroup empty = new VideoGroup();
        empty.setId(1);
        assertEquals(0, adapter.merge(empty, 0, UtubotRowMerge.MAX_ROW_VIDEOS, true));

        assertEquals(Arrays.asList("a", "b"), ids(adapter.getAll()));
        assertEquals(Arrays.asList(), observer.events);
    }

    @Test
    public void aMergeLeavesOtherAdaptersUntouched() {
        VideoGroupObjectAdapter adapter = new VideoGroupObjectAdapter(group(1, -1, "a", "b", "c", "d"), NO_PRESENTER);
        VideoGroupObjectAdapter other = new VideoGroupObjectAdapter(group(1, -1, "a", "b"), NO_PRESENTER);
        RecordingObserver otherObserver = new RecordingObserver();
        other.registerObserver(otherObserver);

        int fresh = adapter.merge(group(1, -1, "x", "b", "y"), 0, UtubotRowMerge.MAX_ROW_VIDEOS, true);

        assertEquals(2, fresh);
        assertEquals(Arrays.asList("a", "b"), ids(other.getAll()));
        assertEquals(Arrays.asList(), otherObserver.events);
    }

    @Test
    public void afterAMergeTheGroupDoesNotAddASecondCopy() {
        VideoGroupObjectAdapter adapter = new VideoGroupObjectAdapter(group(1, -1, "a", "b", "c", "d"), NO_PRESENTER);
        VideoGroup merged = group(2, -1, "x", "b", "y");
        adapter.merge(merged, 0, UtubotRowMerge.MAX_ROW_VIDEOS, true);

        Video sameKey = video("a");
        sameKey.channelId = "other";
        merged.add(sameKey);

        assertEquals(6, merged.getSize());
        assertEquals(1, countVideoId(merged.getVideos(), "a"));
    }

    private static List<String> ids(List<Video> videos) {
        List<String> ids = new ArrayList<>();
        for (Video video : videos) {
            ids.add(video.videoId);
        }
        return ids;
    }

    private static int countVideoId(List<Video> videos, String videoId) {
        int count = 0;
        for (Video video : videos) {
            if (videoId.equals(video.videoId)) {
                count++;
            }
        }
        return count;
    }
}
