package com.liskovsoft.smartyoutubetv2.tv.utubot.harness;

import android.app.Activity;
import android.os.Bundle;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.PlaybackPresenter;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmPlay;

/**
 * Debug builds only. Opens a local media file as a film in the app's own player screen (real controls and dialogs), then finishes:
 * <pre>
 * adb shell am start -n dev.utubot.tv/com.liskovsoft.smartyoutubetv2.tv.utubot.harness.FilmOpenHarnessActivity \
 *     --es progress_id tt0000001 --es url file:///data/data/dev.utubot.tv/files/main_then_commentary.mkv
 * </pre>
 */
public class FilmOpenHarnessActivity extends Activity {
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        String progressId = getIntent().getStringExtra("progress_id");
        String url = getIntent().getStringExtra("url");

        if (progressId != null && url != null) {
            Video video = Video.fromFilm(new UtubotFilmPlay(progressId, "movie", progressId, "Audio track check", null, 0, 0, url, "harness", 0, 0));
            PlaybackPresenter.instance(this).openVideo(video);
        }

        finish();
    }
}
