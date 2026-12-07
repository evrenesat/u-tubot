package com.liskovsoft.smartyoutubetv2.common.misc;

import org.junit.Test;

import java.io.File;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.List;

import static org.junit.Assert.assertTrue;

/**
 * The settings index is made at build time, so app start performs no settings walk: no production class walks the settings
 * (the walker is test-only) and the app reads the index asset only when the user searches.
 */
public class SettingsIndexStartTest {
    private static final String WALKER = "SettingsIndexWalker";

    @Test
    public void noProductionClassWalksTheSettings() throws IOException {
        List<String> offenders = new ArrayList<>();
        for (File source : javaSources(new File("../common/src/main/java"), new File("src/main/java"))) {
            String text = new String(Files.readAllBytes(source.toPath()), StandardCharsets.UTF_8);
            if (text.contains(WALKER) || text.contains("SettingsIndexBuilder")) {
                offenders.add(source.getPath());
            }
        }

        assertTrue("A production class walks the settings: " + offenders, offenders.isEmpty());
    }

    @Test
    public void theAppStartDoesNotStartAWalk() throws IOException {
        File app = findApplication();
        String text = new String(Files.readAllBytes(app.toPath()), StandardCharsets.UTF_8);

        assertTrue("MainApplication starts a settings index", !text.contains("startSettingsIndex") && !text.contains("SettingsIndex"));
    }

    private static File findApplication() {
        for (String root : new String[]{"../smarttubetv/src/main/java", "smarttubetv/src/main/java"}) {
            File file = new File(root, "com/liskovsoft/smartyoutubetv2/tv/ui/main/MainApplication.java");
            if (file.exists()) {
                return file;
            }
        }

        throw new IllegalStateException("MainApplication.java not found");
    }

    private static List<File> javaSources(File... roots) {
        List<File> result = new ArrayList<>();
        for (File root : roots) {
            collect(root, result);
        }

        return result;
    }

    private static void collect(File dir, List<File> result) {
        File[] files = dir.listFiles();
        if (files == null) {
            return;
        }

        for (File file : files) {
            if (file.isDirectory()) {
                collect(file, result);
            } else if (file.getName().endsWith(".java")) {
                result.add(file);
            }
        }
    }
}
