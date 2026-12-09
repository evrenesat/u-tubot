package com.liskovsoft.smartyoutubetv2.tv.utubot.harness;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;

import com.liskovsoft.smartyoutubetv2.tv.utubot.UtubotBriefingActivity;

/**
 * Debug builds only. Opens the briefing screen (the backend's template with its fixture) the way the app will open it, then
 * finishes, so a happy-path step can start it with one `am start` (scripts/happy_path/run.py, step 8):
 * <pre>
 * adb shell am start -n dev.utubot.tv/com.liskovsoft.smartyoutubetv2.tv.utubot.harness.BriefingHarnessActivity
 * </pre>
 */
public class BriefingHarnessActivity extends Activity {
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        startActivity(new Intent(this, UtubotBriefingActivity.class));
        finish();
    }
}
