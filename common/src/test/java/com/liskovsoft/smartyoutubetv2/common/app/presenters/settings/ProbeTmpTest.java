package com.liskovsoft.smartyoutubetv2.common.app.presenters.settings;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class ProbeTmpTest {
    @Test
    public void dump() throws Exception {
        SettingsIndex index = SettingsIndexBuilder.build(RuntimeEnvironment.getApplication());
        StringBuilder sb = new StringBuilder();
        sb.append("entries=").append(index.getEntries().size()).append('\n');
        for (SettingsIndex.Entry e : index.getEntries()) {
            sb.append(e.path).append(" | ").append(e.dialogTitle).append(" | ").append(e.rowTitle).append('\n');
        }
        java.nio.file.Files.write(java.nio.file.Paths.get("/tmp/run-2388/tmp/opencode/probe.txt"), sb.toString().getBytes("UTF-8"));
    }
}
