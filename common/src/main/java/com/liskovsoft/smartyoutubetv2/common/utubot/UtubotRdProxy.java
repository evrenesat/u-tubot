package com.liskovsoft.smartyoutubetv2.common.utubot;

import androidx.annotation.Nullable;

import java.io.IOException;
import java.net.ConnectException;
import java.net.InetSocketAddress;
import java.net.SocketTimeoutException;
import java.net.URI;
import java.net.URISyntaxException;
import java.net.UnknownHostException;
import java.util.Locale;

import okhttp3.Credentials;
import okhttp3.HttpUrl;
import okhttp3.OkHttpClient;

/**
 * Routes Real-Debrid traffic through the owner's home proxy when the proxy setting is on. The proxy address is a
 * setting value (http://host:port or socks5://host:port); optional credentials are kept like the Real-Debrid token
 * and are never put in a log line, an error message or a diagnostics report.
 *
 * <p>When the proxy is on, an unreachable proxy is an error ({@value #UNREACHABLE}); there is no direct fallback.
 */
public final class UtubotRdProxy {
    public static final String UNREACHABLE = "Real-Debrid proxy unreachable";
    public static final String[] RD_HOST_SUFFIXES = {"real-debrid.com", "rdeb.io", "debrid.it"};
    private static volatile String sLastError;

    private UtubotRdProxy() {
    }

    public static final class Config {
        public final boolean enabled;
        public final String url;
        public final String username;
        public final String password;
        final java.net.Proxy.Type type;
        final String host;
        final int port;
        final boolean valid;

        Config(boolean enabled, @Nullable String url, @Nullable String username, @Nullable String password) {
            this.enabled = enabled;
            this.url = url == null ? "" : url.trim();
            this.username = username == null ? "" : username.trim();
            this.password = password == null ? "" : password.trim();

            java.net.Proxy.Type parsedType = null;
            String parsedHost = "";
            int parsedPort = 0;
            boolean parsedValid = false;

            if (!this.url.isEmpty()) {
                try {
                    URI uri = new URI(this.url);
                    String scheme = uri.getScheme();
                    String path = uri.getPath();

                    if (scheme != null && ("http".equalsIgnoreCase(scheme) || "socks5".equalsIgnoreCase(scheme))
                            && uri.getHost() != null && uri.getPort() > 0 && uri.getPort() <= 65535
                            && uri.getUserInfo() == null && uri.getQuery() == null && uri.getFragment() == null
                            && (path == null || path.isEmpty() || "/".equals(path))) {
                        parsedType = "http".equalsIgnoreCase(scheme) ? java.net.Proxy.Type.HTTP : java.net.Proxy.Type.SOCKS;
                        parsedHost = uri.getHost();
                        parsedPort = uri.getPort();
                        parsedValid = true;
                    }
                } catch (URISyntaxException ignored) {
                }
            }

            this.type = parsedType;
            this.host = parsedHost;
            this.port = parsedPort;
            this.valid = parsedValid;
        }
    }

    public static Config fromSettings(UtubotSettings settings) {
        return new Config(settings.isFilmsRdProxyEnabled(), settings.getFilmsRdProxyUrl(),
                settings.getFilmsRdProxyUsername(), settings.getFilmsRdProxyPassword());
    }

    public static Config of(boolean enabled, @Nullable String url, @Nullable String username, @Nullable String password) {
        return new Config(enabled, url, username, password);
    }

    /** Whether a host is Real-Debrid's or one of its direct-link hosts */
    public static boolean isRdHost(@Nullable String host) {
        if (host == null) {
            return false;
        }

        String lower = host.toLowerCase(Locale.US);

        for (String suffix : RD_HOST_SUFFIXES) {
            if (lower.equals(suffix) || lower.endsWith("." + suffix)) {
                return true;
            }
        }

        return false;
    }

    /** Whether an address belongs to a Real-Debrid host */
    public static boolean isRdUrl(@Nullable String url) {
        if (url == null) {
            return false;
        }

        HttpUrl parsed = HttpUrl.parse(url);
        return parsed != null && isRdHost(parsed.host());
    }

    /**
     * Applies the configured proxy to an OkHttp builder. Off leaves the builder as it is. An enabled but unusable
     * address is an unreachable proxy (no direct call).
     */
    public static void apply(OkHttpClient.Builder builder, Config config) throws IOException {
        if (!config.enabled) {
            return;
        }

        if (!config.valid) {
            markUnreachable();
            throw new IOException(UNREACHABLE);
        }

        builder.proxy(new java.net.Proxy(config.type, InetSocketAddress.createUnresolved(config.host, config.port)));

        if (!config.username.isEmpty() || !config.password.isEmpty()) {
            builder.proxyAuthenticator((route, response) -> {
                if (response.request().header("Proxy-Authorization") != null) {
                    return null;
                }

                String credential = Credentials.basic(config.username, config.password);
                return response.request().newBuilder().header("Proxy-Authorization", credential).build();
            });
        }
    }

    /** True for a transport failure that means the proxy could not be reached */
    public static boolean isConnectFailure(IOException error) {
        return error instanceof ConnectException || error instanceof UnknownHostException
                || error instanceof SocketTimeoutException;
    }

    /** The clear message when the error is a proxy failure, else null */
    @Nullable
    public static String userMessage(@Nullable Throwable error) {
        Throwable current = error;

        while (current != null) {
            String message = current.getMessage();

            if (message != null && message.contains(UNREACHABLE)) {
                return UNREACHABLE;
            }

            Throwable cause = current.getCause();

            if (cause == current) {
                break;
            }

            current = cause;
        }

        return null;
    }

    public static void markUnreachable() {
        sLastError = UNREACHABLE;
    }

    public static void clearError() {
        sLastError = null;
    }

    @Nullable
    public static String lastError() {
        return sLastError;
    }

    public static void resetForTesting() {
        sLastError = null;
    }
}
