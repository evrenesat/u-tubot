package com.liskovsoft.smartyoutubetv2.common.utubot;

import androidx.annotation.Nullable;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;

/**
 * A poster of the Films section of the main browse screen: what the film details screen needs to open. It marks the card
 * ({@code Video.filmCard}); the card is never played from YouTube.
 */
public final class UtubotFilmCard {
    public final String type;
    public final String id;
    public final String name;
    public final String poster;
    /** The episode the card opens (0 for a film, or a card that names no episode) */
    public final int season;
    public final int episode;
    /** The release year as the catalogue gives it; empty when unknown */
    public final String year;
    /** The IMDb score of the title (0 to 10), as {@link UtubotFilmRatings.Score#imdb} gives it; 0 when unknown */
    public volatile double imdb;

    public UtubotFilmCard(String type, String id, String name, String poster) {
        this(type, id, name, poster, 0, 0);
    }

    public UtubotFilmCard(String type, String id, String name, String poster, int season, int episode) {
        this(type, id, name, poster, season, episode, "");
    }

    public UtubotFilmCard(String type, String id, String name, String poster, int season, int episode, @Nullable String year) {
        this.type = type;
        this.id = id;
        this.name = name;
        this.poster = poster;
        this.season = season;
        this.episode = episode;
        this.year = year == null ? "" : year;
    }

    /**
     * Whether the YouTube-only features (the Glance and Summary triggers, cut badges, the video menu, watched-on-YouTube marks)
     * apply to the card. A film poster has none of them.
     */
    public static boolean hasYouTubeFeatures(@Nullable Video video) {
        return video != null && video.filmCard == null;
    }
}
