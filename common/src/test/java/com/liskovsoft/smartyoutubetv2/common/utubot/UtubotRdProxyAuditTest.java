package com.liskovsoft.smartyoutubetv2.common.utubot;

import org.junit.Test;

import java.io.File;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.TreeSet;

import static org.junit.Assert.assertTrue;

/**
 * A client added to the TV must say whether it can carry a Real-Debrid address. Real-Debrid bans an account used from more than one IP
 * address, so every client that can read a film leaves through {@link UtubotRdProxy}. This test finds every source file of the
 * u·tubot code that builds or opens an HTTP client; a file in MUST_USE_PROXY has to name {@code UtubotRdProxy}, any other file has to be
 * in NOT_REAL_DEBRID with the reason it never carries a Real-Debrid address. A file in neither table, or an entry that matches no
 * file any more, fails the build.
 *
 * <p>The limit: it is a file-level net. It does not prove that every client inside a proxied file uses the proxy; the behaviour of the
 * proxied files is proven by {@code UtubotRdProxyTest} and {@code UtubotStreamLengthTest}.
 */
public class UtubotRdProxyAuditTest {
    private static final String COMMON = "common/src/main/java/com/liskovsoft/smartyoutubetv2/common/";
    private static final String[] ROOTS = {
            COMMON + "utubot",
            COMMON + "diagnostics",
            COMMON + "exoplayer/ExoMediaSourceFactory.java",
            COMMON + "exoplayer/controller/ExoPlayerController.java",
            "smarttubetv/src/stutubot"
    };
    private static final String[] CLIENT_PATTERNS = {"OkHttpClient.Builder", "OkHttpManager.instance", "HttpURLConnection",
            "openConnection(", "MediaMetadataRetriever", "setDataSource(", "DefaultHttpDataSource", "OkHttpDataSource", "CronetDataSource",
            "DefaultDataSourceFactory", "new URL("};
    private static final String[] MUST_USE_PROXY = {"UtubotRealDebridClient.java", "ExoMediaSourceFactory.java", "UtubotStreamLength.java"};
    private static final Map<String, String> NOT_REAL_DEBRID = new HashMap<>();

    static {
        NOT_REAL_DEBRID.put("DataSubmitter.java", "the diagnostics upload to the u-tubot backend");
        NOT_REAL_DEBRID.put("ExoPlayerController.java", "film subtitle files, read from the TV's own storage");
        NOT_REAL_DEBRID.put("UtubotCaptions.java", "caption files from the backend or the local store");
        NOT_REAL_DEBRID.put("UtubotClient.java", "the u-tubot backend");
        NOT_REAL_DEBRID.put("UtubotClientCaptions.java", "YouTube caption tracks");
        NOT_REAL_DEBRID.put("UtubotFilmsCatalog.java", "the film catalogue (Cinemeta)");
        NOT_REAL_DEBRID.put("UtubotRdProxy.java", "the proxy itself: it applies the proxy to a client and opens no connection of its own");
        NOT_REAL_DEBRID.put("UtubotStremioClient.java", "the u-tubot backend, which holds the Stremio login; never carries the Real-Debrid key");
        NOT_REAL_DEBRID.put("UtubotYouTubeSearch.java", "the global search of the backend");
    }

    @Test
    public void everyClientBuildingFileIsClassified() throws Exception {
        List<String> unknown = new ArrayList<>();

        for (Map.Entry<String, String> hit : clientFiles().entrySet()) {
            String name = hit.getKey();

            if (!Arrays.asList(MUST_USE_PROXY).contains(name) && !NOT_REAL_DEBRID.containsKey(name)) {
                unknown.add(name + " (" + hit.getValue() + ")");
            }
        }

        assertTrue("A file builds an HTTP client and is not classified. If it can carry a Real-Debrid address it must use UtubotRdProxy and "
                + "go in MUST_USE_PROXY, else go in NOT_REAL_DEBRID with the reason: " + unknown, unknown.isEmpty());
    }

    @Test
    public void theProxiedFilesNameTheProxy() throws Exception {
        List<String> missing = new ArrayList<>();
        Map<String, File> files = sourceFiles();

        for (String name : MUST_USE_PROXY) {
            File file = files.get(name);

            if (file == null || !read(file).contains("UtubotRdProxy")) {
                missing.add(name);
            }
        }

        assertTrue("These files must use UtubotRdProxy: " + missing, missing.isEmpty());
    }

    @Test
    public void theTablesHaveNoStaleEntries() throws Exception {
        Map<String, String> found = clientFiles();
        TreeSet<String> stale = new TreeSet<>();

        for (String name : MUST_USE_PROXY) {
            if (!found.containsKey(name)) {
                stale.add(name);
            }
        }

        for (String name : NOT_REAL_DEBRID.keySet()) {
            if (!found.containsKey(name)) {
                stale.add(name);
            }
        }

        assertTrue("Table entries that match no client any more: " + stale, stale.isEmpty());
    }

    /** File name to the first pattern found in it */
    private static Map<String, String> clientFiles() throws IOException {
        Map<String, String> result = new HashMap<>();

        for (Map.Entry<String, File> file : sourceFiles().entrySet()) {
            String text = read(file.getValue());

            for (String pattern : CLIENT_PATTERNS) {
                if (text.contains(pattern)) {
                    result.put(file.getKey(), pattern);
                    break;
                }
            }
        }

        return result;
    }

    private static Map<String, File> sourceFiles() {
        Map<String, File> result = new HashMap<>();

        for (String root : ROOTS) {
            collect(locate(root), result);
        }

        assertTrue("No source file was found: the roots moved", !result.isEmpty());

        return result;
    }

    private static void collect(File file, Map<String, File> into) {
        if (file.isDirectory()) {
            File[] children = file.listFiles();

            if (children != null) {
                for (File child : children) {
                    collect(child, into);
                }
            }
        } else if (file.getName().endsWith(".java")) {
            into.put(file.getName(), file);
        }
    }

    private static File locate(String relative) {
        File file = new File(relative);

        return file.exists() ? file : new File("..", relative);
    }

    private static String read(File file) throws IOException {
        return new String(Files.readAllBytes(file.toPath()), StandardCharsets.UTF_8);
    }
}
