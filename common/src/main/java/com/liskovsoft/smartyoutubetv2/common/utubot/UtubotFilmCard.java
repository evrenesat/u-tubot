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
    /** The release year as the catalogue gives it; empty when unknown */
    public final String year;
    /** The IMDb rating as the catalogue gives it (0 to 10 text); empty when unknown */
    public final String rating;

    public UtubotFilmCard(String type, String id, String name, String poster) {
        this(type, id, name, poster, "", "");
    }

    public UtubotFilmCard(String type, String id, String name, String poster, String year, String rating) {
        this.type = type;
        this.id = id;
        this.name = name;
        this.poster = poster;
        this.year = year == null ? "" : year;
        this.rating = rating == null ? "" : rating;
    }

    /**
     * Whether the YouTube-only features (the Glance and Summary triggers, cut badges, the video menu, watched-on-YouTube marks)
     * apply to the card. A film poster has none of them.
     */
    public static boolean hasYouTubeFeatures(@Nullable Video video) {
        return video != null && video.filmCard == null;
    }
}
