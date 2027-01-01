package com.liskovsoft.smartyoutubetv2.common.utubot;

import androidx.annotation.Nullable;

import java.util.regex.Pattern;

import okhttp3.HttpUrl;

/**
 * The address of the briefing template on the backend (ai-backend's GET /briefing/) and the check that keeps the WebView on it:
 * only the backend's own origin is loaded, any other address is refused. Pure, so it is tested without the framework.
 */
public final class UtubotBriefingPage {
    public static final String EXTRA_BRIEFING_ID = "utubot_briefing_id";
    static final String PATH = "/briefing/";
    static final String VIEW_PATH = "/b/";
    static final String TOKEN_QUERY = "token";
    static final String DEMO_QUERY = "demo";
    static final String DEMO_VALUE = "1";
    static final Pattern BRIEFING_ID = Pattern.compile("^[A-Za-z0-9_-]{6,64}$");
    static final Pattern VIEW_TOKEN = Pattern.compile("^[A-Za-z0-9_-]{1,128}$");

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
     * True when the value is a briefing id the backend's briefing routes accept (6 to 64 letters, digits, '_' or '-')
     */
    public static boolean isBriefingId(@Nullable String briefingId) {
        return briefingId != null && BRIEFING_ID.matcher(briefingId).matches();
    }

    /**
     * True when the value is a view token the backend minted (letters, digits, '_' or '-', at most 128 characters)
     */
    public static boolean isViewToken(@Nullable String token) {
        return token != null && VIEW_TOKEN.matcher(token).matches();
    }

    /**
     * The viewer page for one briefing with its short-lived view token (`GET /b/{id}?token=`): the page the WebView loads
     * after `POST /v1/device/briefings/{id}/view`. An invalid base, briefing id or token gives null.
     */
    @Nullable
    public static String viewUrl(@Nullable String baseUrl, @Nullable String briefingId, @Nullable String token) {
        HttpUrl base = baseUrl != null ? HttpUrl.parse(baseUrl.trim()) : null;

        if (base == null || !isBriefingId(briefingId) || !isViewToken(token)) {
            return null;
        }

        return base.newBuilder()
                .encodedPath(VIEW_PATH + briefingId)
                .query(null)
                .addQueryParameter(TOKEN_QUERY, token)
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
