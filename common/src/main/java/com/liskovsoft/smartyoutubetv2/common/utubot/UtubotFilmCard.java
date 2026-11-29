package com.liskovsoft.smartyoutubetv2.common.utubot;

/**
 * A poster of the Films section of the main browse screen: what the film details screen needs to open. It marks the card
 * ({@code Video.filmCard}); the card is never played from YouTube.
 */
public final class UtubotFilmCard {
    public final String type;
    public final String id;
    public final String name;
    public final String poster;

    public UtubotFilmCard(String type, String id, String name, String poster) {
        this.type = type;
        this.id = id;
        this.name = name;
        this.poster = poster;
    }
}
