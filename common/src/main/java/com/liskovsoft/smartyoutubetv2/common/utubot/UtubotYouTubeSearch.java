package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;

import androidx.annotation.Nullable;

import com.liskovsoft.mediaserviceinterfaces.ContentService;
import com.liskovsoft.mediaserviceinterfaces.data.MediaGroup;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.VideoGroup;
import com.liskovsoft.smartyoutubetv2.common.misc.HiddenVideoResolver;
import com.liskovsoft.youtubeapi.service.YouTubeServiceManager;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.IOException;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.TimeUnit;

import io.reactivex.Observable;
import io.reactivex.schedulers.Schedulers;
import okhttp3.HttpUrl;
import okhttp3.OkHttpClient;
import okhttp3.Request;
import okhttp3.Response;

/**
 * The YouTube side of the one search (#392): what the media service answers for the words, as pages of cards, and the next page of a
 * page. The search screen sorts the cards into its rows (see {@link UtubotGlobalSearch#classify}).
 * <p>
 * Emulator checks never reach YouTube, so the developer entry may point the source at a stand-in ({@link #fixture}, see
 * {@code scripts/emulator_mock_films.py}); a normal install never does.
 */
public final class UtubotYouTubeSearch {
    private static final int FIXTURE_TIMEOUT_S = 10;

    /** One answer of the source: the cards as the media service's group, and the token of the page after it (null: the last page) */
    public static final class Page {
        public final VideoGroup group;
        @Nullable
        public final Object next;

        public Page(VideoGroup group, @Nullable Object next) {
            this.group = group;
            this.next = next;
        }
    }

    public interface Source {
        /** The pages of the first answer (the service may answer in several parts); {@code options} are the search settings' filters */
        Observable<Page> search(String text, int options);

        /** The page after the one that gave {@code next} */
        Observable<Page> next(Object next);
    }

    private UtubotYouTubeSearch() {
    }

    /** The source for this install: the stand-in when the developer entry names one, else the media service */
    public static Source forContext(Context context) {
        String fixture = UtubotSettings.instance(context).getSearchFixtureUrl();

        return fixture.isEmpty() ? mediaService(context) : fixture(fixture);
    }

    public static Source mediaService(Context context) {
        ContentService contentService = YouTubeServiceManager.instance().getContentService();

        return new Source() {
            @Override
            public Observable<Page> search(String text, int options) {
                return HiddenVideoResolver.resolveGroups(context, contentService.getSearchObserve(text, options), null)
                        .concatMapIterable(groups -> groups)
                        .map(UtubotYouTubeSearch::page);
            }

            @Override
            public Observable<Page> next(Object next) {
                MediaGroup mediaGroup = (MediaGroup) next;

                return HiddenVideoResolver.resolveGroup(context, contentService.continueGroupObserve(mediaGroup), null)
                        .map(UtubotYouTubeSearch::page);
            }
        };
    }

    private static Page page(MediaGroup mediaGroup) {
        return new Page(VideoGroup.from(mediaGroup), mediaGroup.getNextPageKey() != null ? mediaGroup : null);
    }

    /**
     * A stand-in for YouTube's search: {@code GET <base>/youtube/search?q=...} answers
     * {@code {"rows":[{"kind":"videos|shorts|playlists|channels","items":[{"id","title","author","thumb","duration_s"}]}]}}.
     */
    public static Source fixture(String baseUrl) {
        OkHttpClient client = new OkHttpClient.Builder().connectTimeout(FIXTURE_TIMEOUT_S, TimeUnit.SECONDS)
                .readTimeout(FIXTURE_TIMEOUT_S, TimeUnit.SECONDS).build();

        return new Source() {
            @Override
            public Observable<Page> search(String text, int options) {
                return Observable.fromCallable(() -> fetch(client, baseUrl, text)).subscribeOn(Schedulers.io()).concatMapIterable(pages -> pages);
            }

            @Override
            public Observable<Page> next(Object next) {
                return Observable.empty();
            }
        };
    }

    static List<Page> fetch(OkHttpClient client, String baseUrl, String text) throws IOException {
        HttpUrl url = HttpUrl.parse(baseUrl.replaceAll("/+$", "") + "/youtube/search");

        if (url == null) {
            throw new IOException("The search stand-in address is not valid");
        }

        Request request = new Request.Builder().url(url.newBuilder().addQueryParameter("q", text).build()).get().build();

        try (Response response = client.newCall(request).execute()) {
            if (!response.isSuccessful() || response.body() == null) {
                throw new IOException("YouTube search returned HTTP " + response.code());
            }

            return parse(response.body().string());
        }
    }

    static List<Page> parse(String body) throws IOException {
        try {
            JSONArray rows = new JSONObject(body).optJSONArray("rows");
            List<Page> pages = new ArrayList<>();

            for (int i = 0; rows != null && i < rows.length(); i++) {
                JSONObject row = rows.getJSONObject(i);
                String kind = row.optString("kind", "videos");
                JSONArray items = row.optJSONArray("items");
                List<Video> cards = new ArrayList<>();

                for (int j = 0; items != null && j < items.length(); j++) {
                    cards.add(fixtureCard(kind, items.getJSONObject(j)));
                }

                if (!cards.isEmpty()) {
                    pages.add(new Page(VideoGroup.from(cards), null));
                }
            }

            return pages;
        } catch (JSONException e) {
            throw new IOException("The search stand-in answer is not readable");
        }
    }

    private static Video fixtureCard(String kind, JSONObject item) {
        Video video = new Video();
        String id = item.optString("id", "");

        video.title = item.optString("title", "");
        video.author = item.optString("author", "");
        video.secondTitle = video.author;
        video.cardImageUrl = item.optString("thumb", "");
        video.bgImageUrl = video.cardImageUrl;

        switch (kind) {
            case "playlists":
                video.playlistId = id;
                break;
            case "channels":
                video.channelId = id;
                break;
            case "shorts":
                video.videoId = id;
                video.isShorts = true;
                break;
            default:
                video.videoId = id;
                video.setDurationMs(item.optLong("duration_s", 0) * 1000L);
        }

        return video;
    }
}
