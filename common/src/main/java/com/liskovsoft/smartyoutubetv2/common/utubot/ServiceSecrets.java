package com.liskovsoft.smartyoutubetv2.common.utubot;

import org.json.JSONException;
import org.json.JSONObject;

/**
 * The service secrets a user stores on the server (issue 276): the Real-Debrid token and the stream add-on address, both
 * entered on the web app's Account page. The address may hold the Real-Debrid key itself (Torrentio: {@code realdebrid=KEY}),
 * so neither value is ever logged or put into an error message. The keys match the backend's {@code /v1/me/services/raw} answer.
 */
public final class ServiceSecrets {
    /** The Real-Debrid API token, used only by the TV (one IP per account), never by the server (r22) */
    public static final String REALDEBRID_TOKEN_KEY = "realdebrid_token";
    /** The stream add-on address (Torrentio, Comet or MediaFusion) */
    public static final String ADDON_URL_KEY = "addon_url";

    public final String realDebridToken;
    public final String addonUrl;

    public ServiceSecrets(String realDebridToken, String addonUrl) {
        this.realDebridToken = realDebridToken == null ? "" : realDebridToken;
        this.addonUrl = addonUrl == null ? "" : addonUrl;
    }

    /**
     * The {@code /v1/me/services/raw} answer: the caller's stored secrets, as-is. A missing key is an empty string, never null.
     */
    public static ServiceSecrets fromJson(JSONObject json) throws JSONException {
        return new ServiceSecrets(
                json.optString(REALDEBRID_TOKEN_KEY, ""),
                json.optString(ADDON_URL_KEY, ""));
    }

    /**
     * Writes these into the preferences the films entry reads, keeping the two in step. The web app is the source of truth, but the
     * TV entry stays the fallback: a value the server sends empty never overwrites one the TV already holds, so a token entered only
     * on the TV keeps working when the server has none. A value the server sends is written as-is, so a change on the web app reaches
     * the TV within the next sync.
     */
    public void applyTo(UtubotSettings settings) {
        if (!addonUrl.isEmpty() && !addonUrl.equals(settings.getFilmsAddonUrl())) {
            settings.setFilmsAddonUrl(addonUrl);
        }

        if (!realDebridToken.isEmpty() && !realDebridToken.equals(settings.getFilmsRealDebridToken())) {
            settings.setFilmsRealDebridToken(realDebridToken);
        }
    }
}
