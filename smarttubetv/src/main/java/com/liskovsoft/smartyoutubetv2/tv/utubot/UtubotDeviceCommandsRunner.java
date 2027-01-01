package com.liskovsoft.smartyoutubetv2.tv.utubot;

import android.content.Context;
import android.os.Handler;
import android.os.Looper;

import androidx.annotation.Nullable;

import com.liskovsoft.sharedutils.mylogger.Log;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotClient;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotCommandExecutor;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotDeviceCommand;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotSettings;

import java.io.IOException;
import java.util.List;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicReference;

/**
 * The TV's side of the device command channel (ai/CONTRACT.md, "Device commands"): one long poll stays open for this paired
 * TV while the app runs, each handed command is carried out on the main thread (a show_briefing opens the briefing screen)
 * and acknowledged with done, failed or unsupported. Poll failures back off; a missing connection or token waits without
 * asking. The network runs on its own daemon thread.
 */
public final class UtubotDeviceCommandsRunner {
    private static final String TAG = UtubotDeviceCommandsRunner.class.getSimpleName();
    public static final int POLL_WAIT_MS = 25_000;
    private static final int ACK_TIMEOUT_MS = 10_000;
    private static final long EXECUTE_TIMEOUT_MS = 5_000;
    private static final long MAX_RETRY_MS = 30_000;
    private static UtubotDeviceCommandsRunner sInstance;
    private final Context mContext;
    private final UtubotSettings mSettings;
    private final Handler mMain = new Handler(Looper.getMainLooper());
    private final ExecutorService mNetwork = Executors.newSingleThreadExecutor(runnable -> {
        Thread thread = new Thread(runnable, "utubot-device-commands");
        thread.setDaemon(true);
        return thread;
    });
    private volatile int mErrors;

    private UtubotDeviceCommandsRunner(Context context) {
        mContext = context.getApplicationContext();
        mSettings = UtubotSettings.instance(mContext);
        mSettings.addConnectionListener(() -> mErrors = 0);
    }

    /**
     * Starts the watcher once. Nothing in the other flavors.
     */
    public static synchronized void start(Context context) {
        if (!UtubotSettings.isBuiltIn()) {
            return;
        }

        if (sInstance == null) {
            sInstance = new UtubotDeviceCommandsRunner(context);
            sInstance.mNetwork.execute(sInstance::loop);
        }
    }

    private void loop() {
        while (true) {
            if (!mSettings.isConfigured() || mSettings.getToken().isEmpty()) {
                pause(1_000);
                continue;
            }

            UtubotClient client = new UtubotClient(mSettings.getUrl(), mSettings.getToken()).quiet();

            try {
                List<UtubotDeviceCommand> commands = client.deviceCommands(POLL_WAIT_MS);
                mErrors = 0;

                for (UtubotDeviceCommand command : commands) {
                    String state = runOnMain(command);
                    try {
                        client.ackDeviceCommand(command.id, state, ACK_TIMEOUT_MS);
                    } catch (IOException e) {
                        Log.w(TAG, "Command ack failed: %s", e.getClass().getSimpleName());
                    }
                }
            } catch (IOException e) {
                int errors = ++mErrors;
                pause(retryDelayMs(errors));
                Log.w(TAG, "Command poll failed: %s", e.getClass().getSimpleName());
            }
        }
    }

    @Nullable
    private String runOnMain(UtubotDeviceCommand command) {
        AtomicReference<String> state = new AtomicReference<>(UtubotCommandExecutor.FAILED);
        CountDownLatch latch = new CountDownLatch(1);

        mMain.post(() -> {
            try {
                state.set(UtubotCommandExecutor.execute(command,
                        briefingId -> UtubotBriefingOpen.open(mContext, briefingId)));
            } finally {
                latch.countDown();
            }
        });

        try {
            if (!latch.await(EXECUTE_TIMEOUT_MS, TimeUnit.MILLISECONDS)) {
                return UtubotCommandExecutor.FAILED;
            }
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            return UtubotCommandExecutor.FAILED;
        }

        return state.get();
    }

    private static void pause(long ms) {
        try {
            Thread.sleep(ms);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        }
    }

    /** A moment between poll retries: 1 s, 2 s, 5 s, 10 s, then at most 30 s */
    private static long retryDelayMs(int errors) {
        switch (errors) {
            case 1:
                return 1_000;
            case 2:
                return 2_000;
            case 3:
                return 5_000;
            case 4:
                return 10_000;
            default:
                return MAX_RETRY_MS;
        }
    }
}
