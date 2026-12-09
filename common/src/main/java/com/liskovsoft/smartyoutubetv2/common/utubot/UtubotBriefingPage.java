package com.liskovsoft.smartyoutubetv2.common.utubot;

import androidx.annotation.Nullable;

import okhttp3.HttpUrl;

/**
 * The address of the briefing template on the backend (ai-backend's GET /briefing/) and the check that keeps the WebView on it:
 * only the backend's own origin is loaded, any other address is refused. Pure, so it is tested without the framework.
 */
public final class UtubotBriefingPage {
    static final String PATH = "/briefing/";
    static final String DEMO_QUERY = "demo";
    static final String DEMO_VALUE = "1";

    private UtubotBriefingPage() {
    }

    /**
     * The template with the embedded fixture (?demo=1): the page needs no session for it, so the TV can show a briefing before
     * the briefing routes exist. An empty or unparsable base gives null.
     */
    @Nullable
    public static String demoUrl(@Nullable String baseUrl) {
        HttpUrl base = baseUrl != null ? HttpUrl.parse(baseUrl.trim()) : null;

        if (base == null) {
            return null;
        }

        return base.newBuilder()
                .encodedPath(PATH)
                .query(null)
                .addQueryParameter(DEMO_QUERY, DEMO_VALUE)
                .build()
                .toString();
    }

    /**
     * True when the address is on the backend's origin (scheme, host and port the same as the base). A link out of the page,
     * a file or content address, or an unparsable one is false.
     */
    public static boolean isOwnOrigin(@Nullable String baseUrl, @Nullable String target) {
        HttpUrl base = baseUrl != null ? HttpUrl.parse(baseUrl.trim()) : null;
        HttpUrl url = target != null ? HttpUrl.parse(target.trim()) : null;

        return base != null && url != null
                && base.scheme().equals(url.scheme())
                && base.host().equals(url.host())
                && base.port() == url.port();
    }
}
