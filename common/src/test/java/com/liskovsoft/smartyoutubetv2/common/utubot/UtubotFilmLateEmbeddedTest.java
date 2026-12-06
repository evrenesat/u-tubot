package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.os.Looper;

import com.google.android.exoplayer2.C;
import com.google.android.exoplayer2.Format;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.views.PlaybackView;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.selector.FormatItem;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.selector.TrackSelectorManager;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.selector.track.MediaTrack;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.Shadows;
import org.robolectric.annotation.Config;

import java.lang.reflect.Proxy;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;

import static org.junit.Assert.assertEquals;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotFilmLateEmbeddedTest {
    @Test
    public void theStoredForcedTrackThatAppearsLateIsAppliedAndKept() {
        android.content.Context context = RuntimeEnvironment.getApplication();
        Video video = Video.fromFilm(new UtubotFilmPlay("tt0000003", "movie", "tt0000003", "Film", null, 0, 0, "https://h/f.mkv", "f.mkv", 0, 1));
        UtubotFilmSubtitles.Store store = new UtubotFilmSubtitles.Store(context);
        store.set("tt0000003", new UtubotFilmSubtitles.Choice(UtubotFilmSubtitles.Choice.EMBEDDED, "3", "cs", 0));
        List<FormatItem> formats = new ArrayList<>();
        List<String> applied = new ArrayList<>();
        PlaybackView player = proxy(PlaybackView.class, (name, args) -> {
            if (name.equals("getSubtitleFormats")) return formats;
            if (name.equals("setFormat")) applied.add(((FormatItem) args[0]).getFormatId());
            return null;
        });
        UtubotFilmSubtitlesController controller = new UtubotFilmSubtitlesController() {
            { setAltContext(RuntimeEnvironment.getApplication()); }
            @Override public PlaybackView getPlayer() { return player; }
            @Override public Video getVideo() { return video; }
        };

        controller.onVideoLoaded(video);
        formats.add(track("3", C.SELECTION_FLAG_FORCED));
        formats.add(track("4", 0));
        Shadows.shadowOf(Looper.getMainLooper()).idleFor(Duration.ofSeconds(6));

        assertEquals("[3]", applied.toString());
        assertEquals("3", store.get("tt0000003").id);
        Shadows.shadowOf(Looper.getMainLooper()).idleFor(Duration.ofSeconds(20));
        assertEquals("[3, 3]", applied.toString());
        assertEquals("3", store.get("tt0000003").id);
    }

    private static FormatItem track(String id, int flags) {
        MediaTrack media = MediaTrack.forRendererIndex(TrackSelectorManager.RENDERER_INDEX_SUBTITLE);
        media.format = Format.createTextSampleFormat(id, "application/x-subrip", flags, "cze");
        return proxy(FormatItem.class, (name, args) -> {
            if (name.equals("getFormatId")) return id;
            if (name.equals("getLanguage")) return "cze";
            if (name.equals("getTrack")) return media;
            return null;
        });
    }

    private interface Answer {
        Object call(String name, Object[] args);
    }

    @SuppressWarnings("unchecked")
    private static <T> T proxy(Class<T> type, Answer answer) {
        return (T) Proxy.newProxyInstance(type.getClassLoader(), new Class<?>[]{type}, (self, method, args) -> {
            Object value = answer.call(method.getName(), args);
            if (value != null) return value;
            Class<?> r = method.getReturnType();
            if (r == boolean.class) return false;
            if (r == int.class) return 0;
            if (r == long.class) return 0L;
            if (r == float.class) return 0f;
            if (r == double.class) return 0d;
            return null;
        });
    }
}
