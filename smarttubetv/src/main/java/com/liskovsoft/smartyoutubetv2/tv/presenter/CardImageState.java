package com.liskovsoft.smartyoutubetv2.tv.presenter;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;

import java.util.Map;
import java.util.WeakHashMap;

/**
 * What a card view was bound to and which image it shows. The key is the card's own id (a film's unique film id, a video's id), not
 * the recycled view: a view bound again to another title must not keep the previous title's poster or be taken for the same card.
 */
public final class CardImageState {
    public static final class Shown {
        public final String cardKey;
        public final String requestedUrl;
        public final String loadedUrl;

        Shown(String cardKey, String requestedUrl, String loadedUrl) {
            this.cardKey = cardKey;
            this.requestedUrl = requestedUrl;
            this.loadedUrl = loadedUrl;
        }
    }

    private final Map<Object, Shown> mShown = new WeakHashMap<>();
    private final Map<Object, String> mBound = new WeakHashMap<>();

    /** The unique key of a card: its film id for a poster, its video id otherwise */
    public static String keyOf(Video video) {
        if (video == null) {
            return "";
        }

        if (video.filmCard != null) {
            return "film:" + video.filmCard.type + ":" + video.filmCard.id;
        }

        return "video:" + (video.videoId != null ? video.videoId : String.valueOf(video.getId()));
    }

    public boolean wasBoundTo(Object card, String cardKey) {
        return cardKey != null && cardKey.equals(mBound.get(card));
    }

    public boolean hasBound(Object card) {
        return mBound.containsKey(card);
    }

    public void bind(Object card, String cardKey) {
        mBound.put(card, cardKey);
    }

    /** The card view shows this image for this same card (asked url or the fallback url it came from) */
    public boolean isShown(Object card, String cardKey, String imageUrl) {
        Shown shown = mShown.get(card);

        return imageUrl != null && shown != null && cardKey.equals(shown.cardKey) &&
                (imageUrl.equals(shown.requestedUrl) || imageUrl.equals(shown.loadedUrl));
    }

    public void markShown(Object card, String cardKey, String requestedUrl, String loadedUrl) {
        mShown.put(card, new Shown(cardKey, requestedUrl, loadedUrl));
    }

    /** Forgets the image the card showed, keeping the card it is bound to */
    public void forgetShown(Object card) {
        mShown.remove(card);
    }

    /** Unbound: forget both the shown image and the bound card */
    public void remove(Object card) {
        mShown.remove(card);
        mBound.remove(card);
    }
}
