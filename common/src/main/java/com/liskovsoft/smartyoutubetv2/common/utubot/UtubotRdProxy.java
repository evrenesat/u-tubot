package com.liskovsoft.smartyoutubetv2.common.utubot;

import androidx.annotation.Nullable;

import java.io.IOException;
import java.net.InetSocketAddress;
import java.net.PasswordAuthentication;
import java.net.Proxy;
import java.net.Socket;
import java.net.URI;
import java.net.URISyntaxException;
import java.util.Locale;
import java.util.concurrent.TimeUnit;

import okhttp3.Credentials;
import okhttp3.HttpUrl;
import okhttp3.OkHttpClient;
import okhttp3.Request;
import okhttp3.Response;

/**
 * The one place that decides how Real-Debrid traffic leaves the TV. Real-Debrid bans an account that is used from several IP addresses, so
 * with a proxy set (the owner's home connection) every Real-Debrid request goes through it and nothing else does.
 *
 * <p>Fail closed: a proxy that is set but unreachable, or an address that cannot be read, never turns into a direct connection. The
 * request fails with {@link UnreachableException} ("Real-Debrid proxy unreachable"). An explicit {@link Proxy} on an OkHttp client
 * also replaces the system proxy selector, so OkHttp has no direct route to fall back to.
 *
 * <p>The proxy address and its credentials are secrets (kept like the Real-Debrid token): never logged, never in a message.
 */
public final class UtubotRdProxy {
    public static final String UNREACHABLE = "Real-Debrid proxy unreachable";
    /** A host that ends with one of these (on a label boundary) belongs to Real-Debrid */
    static final String[] RD_HOST_SUFFIXES = {"real-debrid.com", "rdeb.io", "debrid.it", "rdb.so"};
    /** The check of a proxy goes to Real-Debrid's public time service: no key, no account */
    private static final String CHECK_URL = "https://api.real-debrid.com/rest/1.0/time/iso";
    private static final int CHECK_TIMEOUT_MS = 5_000;
    public static final String CHECK_OK = "ok";
    public static final String CHECK_FAILED = "failed";
    public static final String CHECK_OFF = "off";
    private static final String SCHEME_HTTP = "http";
    private static final String[] SOCKS_SCHEMES = {"socks5", "socks5h", "socks"};
    private static final int MAX_PORT = 65_535;
    private static final int PROBE_TIMEOUT_MS = 3_000;
    /** A name that never resolves (RFC 6761): the stand-in proxy of an address that cannot be read, so nothing connects */
    private static final String DEAD_HOST = "rd-proxy.invalid";
    private static final int DEAD_PORT = 9;

    private static volatile Config sCurrent = Config.NONE;
    /**
     * The web proxy's {@link java.net.Authenticator}, published by {@code ProxyManager} when it installs one. The Real-Debrid SOCKS
     * login chains to it, so setting a Real-Debrid proxy never drops the web proxy's login. Android has no {@code Authenticator.getDefault()},
     * so the previous default cannot be read here; it is handed over instead.
     */
    @Nullable
    private static volatile java.net.Authenticator sWebProxyAuth;

    private UtubotRdProxy() {
    }

    /** The proxy the settings hold now; {@link UtubotSettings} keeps it current */
    public static Config current() {
        return sCurrent;
    }

    static void setCurrent(Config config) {
        sCurrent = config == null ? Config.NONE : config;
    }

    /** {@code ProxyManager} calls this with the Authenticator it installs for the web proxy's login; null clears it */
    public static void onWebProxyAuthenticator(@Nullable java.net.Authenticator authenticator) {
        sWebProxyAuth = authenticator;
    }

    /** What the diagnostics report says of the proxy: "off", "reachable" or "unreachable" (a TCP connect to the proxy, so not on the main thread) */
    public static String status() {
        Config config = current();

        return !config.isSet() ? "off" : config.reachable() ? "reachable" : "unreachable";
    }

    /** Whether a host is a Real-Debrid host: real-debrid.com, rdeb.io, debrid.it, rdb.so or any subdomain of them */
    public static boolean isRealDebridHost(@Nullable String host) {
        if (host == null || host.isEmpty()) {
            return false;
        }

        String lower = host.toLowerCase(Locale.US);

        if (lower.endsWith(".")) {
            lower = lower.substring(0, lower.length() - 1);
        }

        for (String suffix : RD_HOST_SUFFIXES) {
            if (lower.equals(suffix) || lower.endsWith("." + suffix)) {
                return true;
            }
        }

        return false;
    }

    /**
     * The host of an address, or null when it has none. Read with OkHttp's lenient parser: {@link java.net.URI}
     * rejects the pipe, braces and spaces the add-on hint and release names carry, and an address it cannot read
     * must not turn into a direct connection.
     */
    @Nullable
    static String hostOf(@Nullable String url) {
        if (url == null) {
            return null;
        }

        HttpUrl parsed = HttpUrl.parse(url.trim());

        return parsed == null ? null : parsed.host();
    }

    /** The Real-Debrid request failed because of the proxy, not because of Real-Debrid; the message is fixed and holds no address */
    public static final class UnreachableException extends IOException {
        public UnreachableException() {
            super(UNREACHABLE);
        }
    }

    /** True for the error of this proxy (also when it is wrapped) */
    public static boolean isUnreachable(@Nullable Throwable error) {
        for (Throwable e = error; e != null; e = e.getCause() == e ? null : e.getCause()) {
            if (e instanceof UnreachableException) {
                return true;
            }
        }

        return false;
    }

    /** The proxy settings: not set (the default), a usable proxy, or set but unreadable (every Real-Debrid request then fails) */
    public static final class Config {
        public static final Config NONE = new Config(false, null, "", "");
        /**
         * The server says this TV must use the proxy, or has not answered yet, and no address is held: set, pointing at nothing, so
         * every Real-Debrid request fails ("unreachable") and none goes direct
         */
        public static final Config BLOCKED = new Config(true, null, "", "");

        private final boolean mSet;
        @Nullable
        private final Proxy mProxy;
        private final String mUser;
        private final String mPassword;

        private Config(boolean set, @Nullable Proxy proxy, String user, String password) {
            mSet = set;
            mProxy = proxy;
            mUser = user;
            mPassword = password;
        }

        /**
         * @param url {@code http://host:port} or {@code socks5://host:port}; empty means no proxy. {@code user:password@} in the address is
         * taken when the separate user is empty.
         */
        public static Config of(@Nullable String url, @Nullable String user, @Nullable String password) {
            String text = url == null ? "" : url.trim();

            if (text.isEmpty()) {
                return NONE;
            }

            String name = user == null ? "" : user.trim();
            String secret = password == null ? "" : password;

            try {
                URI uri = new URI(text);
                String scheme = uri.getScheme() == null ? "" : uri.getScheme().toLowerCase(Locale.US);
                String host = uri.getHost();
                int port = uri.getPort();
                String path = uri.getPath() == null ? "" : uri.getPath();
                boolean socks = isSocksScheme(scheme);

                if (host == null || port < 1 || port > MAX_PORT || !(socks || SCHEME_HTTP.equals(scheme)) || !(path.isEmpty() || path.equals("/"))) {
                    return unreadable();
                }

                String info = uri.getUserInfo();

                if (name.isEmpty() && info != null && !info.isEmpty()) {
                    int colon = info.indexOf(':');
                    name = colon < 0 ? info : info.substring(0, colon);
                    secret = colon < 0 ? "" : info.substring(colon + 1);
                }

                Proxy proxy = new Proxy(socks ? Proxy.Type.SOCKS : Proxy.Type.HTTP, InetSocketAddress.createUnresolved(host, port));

                return new Config(true, proxy, name, secret);
            } catch (URISyntaxException e) {
                return unreadable();
            }
        }

        private static Config unreadable() {
            return new Config(true, null, "", "");
        }

        private static boolean isSocksScheme(String scheme) {
            for (String socks : SOCKS_SCHEMES) {
                if (socks.equals(scheme)) {
                    return true;
                }
            }

            return false;
        }

        /** Whether a usable address is held (false for {@link #NONE}, {@link #BLOCKED} and an address that cannot be read) */
        public boolean hasAddress() {
            return mProxy != null;
        }

        /**
         * One request through the proxy to Real-Debrid's own time service: "ok" when the proxy relayed it (any answer), "failed" when it
         * did not, "off" with no proxy set. Never carries the key. Blocks (up to {@code CHECK_TIMEOUT_MS}); not on the main thread.
         */
        public String check() {
            return checkVia(CHECK_URL);
        }

        String checkVia(String url) {
            if (!mSet) {
                return CHECK_OFF;
            }

            if (mProxy == null) {
                return CHECK_FAILED;
            }

            OkHttpClient client = apply(new OkHttpClient.Builder().connectTimeout(CHECK_TIMEOUT_MS, TimeUnit.MILLISECONDS)
                    .readTimeout(CHECK_TIMEOUT_MS, TimeUnit.MILLISECONDS).followRedirects(false)).build();

            try (Response ignored = client.newCall(new Request.Builder().url(url).get().build()).execute()) {
                return CHECK_OK;
            } catch (IOException | RuntimeException e) {
                return CHECK_FAILED;
            }
        }

        /** Whether a proxy is set (Real-Debrid traffic is then never direct) */
        public boolean isSet() {
            return mSet;
        }

        /** The proxy of this config; a stand-in that never connects when the address cannot be read; null when none is set */
        @Nullable
        public Proxy proxy() {
            if (!mSet) {
                return null;
            }

            return mProxy != null ? mProxy : new Proxy(Proxy.Type.HTTP, InetSocketAddress.createUnresolved(DEAD_HOST, DEAD_PORT));
        }

        /**
         * Puts every request of the client through the proxy, with its credentials. A config that is not set leaves the client as it is.
         */
        public OkHttpClient.Builder apply(OkHttpClient.Builder builder) {
            Proxy proxy = proxy();

            if (proxy == null) {
                return builder;
            }

            builder.proxy(proxy);

            if (mProxy != null && !mUser.isEmpty()) {
                if (proxy.type() == Proxy.Type.SOCKS) {
                    SocksCredentials.install(mProxy.address(), mUser, mPassword);
                } else {
                    builder.proxyAuthenticator((route, response) -> response.request().header("Proxy-Authorization") != null ? null
                            : response.request().newBuilder().header("Proxy-Authorization", Credentials.basic(mUser, mPassword)).build());
                }
            }

            return builder;
        }

        /**
         * Whether a stream address goes through the proxy: a Real-Debrid host, or the stream add-on's own host (its links redirect to
         * Real-Debrid, and the redirect stays on the same client). An address whose host cannot be read is routed too (fail closed:
         * an unreadable address must never turn into a direct connection). False when no proxy is set.
         */
        public boolean routes(@Nullable String url, @Nullable String addonUrl) {
            if (!mSet) {
                return false;
            }

            String host = hostOf(url);

            if (host == null) {
                return true;
            }

            String addonHost = hostOf(addonUrl);

            return isRealDebridHost(host) || addonHost != null && addonHost.equalsIgnoreCase(host);
        }

        /** Whether the proxy accepts a TCP connection now; only the proxy is contacted. False when the address cannot be read. */
        public boolean reachable() {
            if (!mSet) {
                return true;
            }

            if (mProxy == null) {
                return false;
            }

            InetSocketAddress address = (InetSocketAddress) mProxy.address();

            try (Socket socket = new Socket()) {
                socket.connect(new InetSocketAddress(address.getHostString(), address.getPort()), PROBE_TIMEOUT_MS);

                return true;
            } catch (IOException | RuntimeException e) {
                return false;
            }
        }

        /**
         * The error a request that went through this proxy should end with: {@link UnreachableException} when the proxy cannot be
         * reached, the original error otherwise (the proxy works, so the failure is Real-Debrid's or the add-on's).
         */
        public IOException classify(IOException error) {
            if (!mSet || error instanceof UnreachableException) {
                return error;
            }

            return reachable() ? error : new UnreachableException();
        }
    }

    /**
     * SOCKS5 asks the platform's {@link java.net.Authenticator} for the proxy login; this one answers for the proxy only. The JVM asks
     * for a SOCKS5 login with requestor type SERVER and protocol SOCKS5 (never PROXY), so the match is on the protocol, the host and the
     * port. One instance is installed for the whole process (never a new one per request) and chains to the web proxy's Authenticator
     * ({@link #onWebProxyAuthenticator}), so setting a Real-Debrid proxy never drops the web proxy's login.
     */
    private static final class SocksCredentials extends java.net.Authenticator {
        /** This proxy's login and the Authenticator to chain to, swapped as one value so a request never sees a half-updated set */
        private static final class Credential {
            final String mHost;
            final int mPort;
            final PasswordAuthentication mLogin;
            @Nullable
            final java.net.Authenticator mNext;

            Credential(String host, int port, PasswordAuthentication login, @Nullable java.net.Authenticator next) {
                mHost = host;
                mPort = port;
                mLogin = login;
                mNext = next;
            }
        }

        private static volatile SocksCredentials sInstalled;
        @Nullable
        private volatile Credential mCredential;

        private SocksCredentials() {
        }

        /** Points the one process-wide Authenticator at this proxy's login; installs it once, then re-points it (never a new one per request) */
        static synchronized void install(java.net.SocketAddress proxy, String user, String password) {
            InetSocketAddress address = (InetSocketAddress) proxy;
            SocksCredentials installed = sInstalled;

            if (installed == null) {
                installed = new SocksCredentials();
                sInstalled = installed;
            }

            // the web proxy may have published its login since the last request
            installed.mCredential = new Credential(address.getHostString(), address.getPort(),
                    new PasswordAuthentication(user, password.toCharArray()), sWebProxyAuth);
            java.net.Authenticator.setDefault(installed);
        }

        @Override
        protected PasswordAuthentication getPasswordAuthentication() {
            Credential credential = mCredential;

            if (credential == null) {
                return null;
            }

            String protocol = getRequestingProtocol();
            boolean socks = protocol != null && protocol.toUpperCase(Locale.US).startsWith("SOCKS");
            boolean ours = socks && getRequestingPort() == credential.mPort && credential.mHost.equalsIgnoreCase(getRequestingHost());

            if (ours) {
                return credential.mLogin;
            }

            return credential.mNext == null ? null : askOf(credential.mNext);
        }

        /** The answer of the Authenticator this one chains to; its method is protected in {@code java.net}, so reflection bridges the package */
        @Nullable
        private static PasswordAuthentication askOf(java.net.Authenticator next) {
            for (Class<?> type = next.getClass(); type != null; type = type.getSuperclass()) {
                try {
                    java.lang.reflect.Method method = type.getDeclaredMethod("getPasswordAuthentication");
                    method.setAccessible(true);

                    return (PasswordAuthentication) method.invoke(next);
                } catch (NoSuchMethodException e) {
                    // not declared here: a superclass may be
                } catch (ReflectiveOperationException | RuntimeException e) {
                    return null;
                }
            }

            return null;
        }
    }
}
