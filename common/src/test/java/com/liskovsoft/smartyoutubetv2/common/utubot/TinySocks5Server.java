package com.liskovsoft.smartyoutubetv2.common.utubot;

import java.io.DataInputStream;
import java.io.DataOutputStream;
import java.io.IOException;
import java.net.InetAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.nio.charset.StandardCharsets;

/**
 * A minimal SOCKS5 server that demands a username/password login and records what the client sent: the handshake is what the tests
 * check, so the connection is never relayed anywhere.
 */
public final class TinySocks5Server {
    private final ServerSocket mSocket;
    private volatile boolean mStopped;
    private volatile String mUser;
    private volatile String mPassword;

    public TinySocks5Server() throws IOException {
        mSocket = new ServerSocket(0, 0, InetAddress.getByName("127.0.0.1"));
        Thread thread = new Thread(this::acceptLoop, "tiny-socks5");
        thread.setDaemon(true);
        thread.start();
    }

    public int getPort() {
        return mSocket.getLocalPort();
    }

    /** The user the last client logged in with; null until one does */
    public String user() {
        return mUser;
    }

    /** The password the last client logged in with; null until one does */
    public String password() {
        return mPassword;
    }

    /** True once a client has logged in, waiting up to {@code millis} for one */
    public boolean awaitLogin(long millis) throws InterruptedException {
        long deadline = System.currentTimeMillis() + millis;

        while (mUser == null && System.currentTimeMillis() < deadline) {
            Thread.sleep(20);
        }

        return mUser != null;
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
            DataInputStream in = new DataInputStream(s.getInputStream());
            DataOutputStream out = new DataOutputStream(s.getOutputStream());
            in.readUnsignedByte(); // version
            int methods = in.readUnsignedByte();
            in.readFully(new byte[methods]);
            out.write(new byte[]{5, 2}); // only the username/password login is accepted
            out.flush();

            if (in.readUnsignedByte() != 1) {
                return; // the client had no login to send
            }

            int userLength = in.readUnsignedByte();
            byte[] user = new byte[userLength];
            in.readFully(user);
            int passwordLength = in.readUnsignedByte();
            byte[] password = new byte[passwordLength];
            in.readFully(password);
            mUser = new String(user, StandardCharsets.UTF_8);
            mPassword = new String(password, StandardCharsets.UTF_8);
            out.write(new byte[]{1, 0}); // the login is accepted
            out.flush();

            // the connect request is read and accepted; nothing is relayed
            in.readUnsignedByte();
            in.readUnsignedByte();
            in.readUnsignedByte();
            int type = in.readUnsignedByte();

            if (type == 1) {
                in.readFully(new byte[4]);
            } else if (type == 3) {
                int length = in.readUnsignedByte();
                in.readFully(new byte[length]);
            }

            in.readUnsignedByte();
            in.readUnsignedByte();
            out.write(new byte[]{5, 0, 0, 1, 0, 0, 0, 0, 0, 80});
            out.flush();
        } catch (IOException ignored) {
        }
    }
}