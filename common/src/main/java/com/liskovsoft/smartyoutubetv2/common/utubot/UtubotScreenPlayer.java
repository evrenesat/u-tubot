package com.liskovsoft.smartyoutubetv2.common.utubot;

import androidx.annotation.Nullable;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.Playlist;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.BasePlayerController;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.controllers.SuggestionsController;
import com.liskovsoft.smartyoutubetv2.common.app.views.PlaybackView;

/**
 * Tells the screen reporter what the player shows: the video or film, its position, duration and paused state. Played, paused,
 * sought and finished are the moments the state changes; the reporter's heartbeat covers the rest while the player runs.
 */
public class UtubotScreenPlayer extends BasePlayerController {
    private static final double MS_PER_S = 1_000.0;

    @Override
    public void onVideoLoaded(Video item) {
        playing(true);
        UtubotScreenShare.setScreen(item.isFilm() ? UtubotScreenState.FILM : UtubotScreenState.PLAYER);
        report(item);
    }

    @Override
    public void onPlay() {
        playing(true);
        report(getPlayer() == null ? null : getPlayer().getVideo());
    }

    @Override
    public void onPause() {
        playing(false);
        report(getPlayer() == null ? null : getPlayer().getVideo());
    }

    @Override
    public void onSeekEnd() {
        report(getPlayer() == null ? null : getPlayer().getVideo());
    }

    @Override
    public void onFinish() {
        playing(false);
        UtubotScreenShare.setPlayback(null, null);
    }

    private void playing(boolean playing) {
        UtubotScreenShare.setPlaying(getContext(), playing);
    }

    private void report(@Nullable Video video) {
        PlaybackView player = getPlayer();

        if (player == null || video == null) {
            return;
        }

        UtubotScreenState.Playback playback = new UtubotScreenState.Playback(
                video.isFilm() ? null : video.videoId,
                video.isFilm() ? null : video.getTitle(),
                player.getPositionMs() / MS_PER_S,
                player.getDurationMs() / MS_PER_S,
                !player.isPlaying(),
                video.isFilm() ? video.film : null,
                player.getSpeed())
                .withNext(video.isFilm() ? null : nextCard());

        UtubotScreenShare.setNextResolver(this::nextCard);
        UtubotScreenShare.setPlayback(playback, player);
    }

    /**
     * The video that plays next as the player itself resolves it — the same source as the "Next: …" title: the suggestions controller
     * (its queue first, then the autoplay suggestion and the section continuation), the app's playlist alone when that controller is
     * not reachable; a read that never moves the playlist
     */
    @Nullable
    private UtubotScreenState.Card nextCard() {
        SuggestionsController suggestions = getController(SuggestionsController.class);
        Video next = suggestions != null ? suggestions.getNext() : Playlist.instance().getNext();

        return UtubotScreenReporter.cardOf(next);
    }
}
