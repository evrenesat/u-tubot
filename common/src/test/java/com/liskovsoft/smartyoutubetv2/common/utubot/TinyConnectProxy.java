package com.liskovsoft.smartyoutubetv2.common.utubot;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.InetAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import androidx.annotation.Nullable;

import java.util.List;
import java.util.concurrent.CopyOnWriteArrayList;

import okhttp3.Credentials;

/**
 * A loopback proxy that answers CONNECT only, as the owner's home proxy does: the first request of a client that has not sent its login
 * gets a 407 with {@code Proxy-Authenticate: Basic}, the one that carries it gets {@code 200 Connection established} and then a closed
 * tunnel (no TLS server stands behind it, so the client's handshake fails). A plain request is refused with a 405, so a client that
 * never sends a CONNECT is caught too. Nothing leaves the machine: the target is only recorded.
 */
public final class TinyConnectProxy {
    /** One request the proxy saw: its line, the login it carried ("" when none), and the code the proxy answered */
    public static final class Attempt {
        public final String method;
        public final String target;
        public final String authorization;
        public final int answered;

        Attempt(String method, String target, String authorization, int answered) {
            this.method = method;
            this.target = target;
            this.authorization = authorization;
            this.answered = answered;
        }

        @Override
        public String toString() {
            return method + " " + target + (authorization.isEmpty() ? " (no login)" : " (login)") + " answered " + answered;
        }
    }

    private final ServerSocket mSocket;
    private final String mLogin;
    private final List<Attempt> mAttempts = new CopyOnWriteArrayList<>();
    private volatile boolean mStopped;

    public TinyConnectProxy(String user, String password) throws IOException {
        mSocket = new ServerSocket(0, 0, InetAddress.getByName("127.0.0.1"));
        mLogin = Credentials.basic(user, password);
        Thread thread = new Thread(this::acceptLoop, "tiny-connect-proxy");
        thread.setDaemon(true);
        thread.start();
    }

    public int getPort() {
        return mSocket.getLocalPort();
    }

    public List<Attempt> attempts() {
        return List.copyOf(mAttempts);
    }

    /** Waits for {@code count} requests, so a test never reads the list before the client has sent them */
    public boolean awaitAttempts(int count, long timeoutMs) throws InterruptedException {
        long until = System.currentTimeMillis() + timeoutMs;

        while (System.currentTimeMillis() < until) {
            if (mAttempts.size() >= count) {
                return true;
            }

            Thread.sleep(20);
        }

        return mAttempts.size() >= count;
    }

    /** Waits for a request that carried {@code authorization}, so a test never reads the list before the client has sent it */
    public boolean awaitAuthorization(String authorization, long timeoutMs) throws InterruptedException {
        long until = System.currentTimeMillis() + timeoutMs;

        while (System.currentTimeMillis() < until) {
            for (Attempt attempt : mAttempts) {
                if (authorization.equals(attempt.authorization)) {
                    return true;
                }
            }

            Thread.sleep(20);
        }

        return false;
    }

    /** The request that carried {@code authorization}, or null when none did */
    @Nullable
    public Attempt withAuthorization(String authorization) {
        for (Attempt attempt : mAttempts) {
            if (authorization.equals(attempt.authorization)) {
                return attempt;
            }
        }

        return null;
    }

    public void stop() {
        mStopped = true;

        try {
            mSocket.close();
        } catch (IOException ignored) {
        }
    }

    private void acceptLoop() {
        while (!mStopped) {
            try {
                Socket socket = mSocket.accept();
                Thread worker = new Thread(() -> serve(socket));
                worker.setDaemon(true);
                worker.start();
            } catch (IOException e) {
                return;
            }
        }
    }

    private void serve(Socket socket) {
        try (Socket s = socket) {
            BufferedReader in = new BufferedReader(new InputStreamReader(s.getInputStream(), StandardCharsets.UTF_8));
            String requestLine = in.readLine();

            if (requestLine == null) {
                mAttempts.add(new Attempt("(closed)", "", "", 0));

                return;
            }

            String[] first = requestLine.split(" ");
            String authorization = "";
            String line;

            while ((line = in.readLine()) != null && !line.isEmpty()) {
                int colon = line.indexOf(':');

                if (colon > 0 && "proxy-authorization".equals(line.substring(0, colon).trim().toLowerCase())) {
                    authorization = line.substring(colon + 1).trim();
                }
            }

            OutputStream out = s.getOutputStream();
            int answered;

            if (!"CONNECT".equals(first[0])) {
                answered = 405;
                out.write("HTTP/1.1 405 Method Not Allowed\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".getBytes(StandardCharsets.UTF_8));
            } else if (!mLogin.equals(authorization)) {
                answered = 407;
                out.write(("HTTP/1.1 407 Proxy Authentication Required\r\nProxy-Authenticate: Basic realm=\"rd\"\r\nContent-Length: 0\r\n"
                        + "Connection: close\r\n\r\n").getBytes(StandardCharsets.UTF_8));
            } else {
                answered = 200;
                out.write("HTTP/1.1 200 Connection established\r\n\r\n".getBytes(StandardCharsets.UTF_8));
            }

            out.flush();
            mAttempts.add(new Attempt(first[0], first.length > 1 ? first[1] : "", authorization, answered));
        } catch (IOException ignored) {
        } catch (RuntimeException e) {
            System.err.println("tiny-connect-proxy: " + e);
        }
    }
}