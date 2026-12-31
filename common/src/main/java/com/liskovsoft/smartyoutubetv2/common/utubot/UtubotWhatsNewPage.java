package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.text.TextUtils;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotChangelog.Entry;

import java.util.ArrayList;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import java.util.TimeZone;

public final class UtubotWhatsNewPage {
    public static final String UPDATE_LINK = "utubot-update:now";

    public static final class Labels {
        public final String installed;
        public final String notInstalled;
        public final String update;
        public final String server;
        public final String noChanges;
        public final String noNotes;

        public Labels(String installed, String notInstalled, String update, String server, String noChanges, String noNotes) {
            this.installed = installed;
            this.notInstalled = notInstalled;
            this.update = update;
            this.server = server;
            this.noChanges = noChanges;
            this.noNotes = noNotes;
        }
    }

    public final String html;
    public final String text;
    public final int versions;
    public final String updateLabel;

    private UtubotWhatsNewPage(String html, String text, int versions, String updateLabel) {
        this.html = html;
        this.text = text;
        this.versions = versions;
        this.updateLabel = updateLabel;
    }

    public static UtubotWhatsNewPage build(List<Entry> app, List<Entry> backend, String installed, String newer,
                                           TimeZone zone, Labels labels) {
        String installedVersion = installed == null ? "" : installed;
        String newerVersion = newer == null ? "" : newer;

        List<Entry> sorted = new ArrayList<>(app == null ? Collections.emptyList() : app);
        Collections.sort(sorted, (a, b) -> UtubotChangelog.compareVersions(b.version, a.version));

        List<Block> appBlocks = new ArrayList<>();
        Set<String> seenVersions = new HashSet<>();
        boolean installedFound = false;

        for (Entry entry : sorted) {
            if (!seenVersions.add(entry.version)) {
                continue;
            }

            boolean isInstalled = !installedVersion.isEmpty() && entry.version.equals(installedVersion);
            if (isInstalled) {
                installedFound = true;
            }

            List<String[]> lines = UtubotChangelog.visibleLines(entry);
            if (lines.isEmpty()) {
                if (!isInstalled) {
                    continue;
                }
                lines = Collections.singletonList(new String[]{null, labels.noChanges});
            }

            appBlocks.add(new Block(entry.version,
                    heading(entry.version, entry.atMs, zone, installedVersion, labels), lines));
        }

        if (!installedVersion.isEmpty() && !installedFound) {
            int index = 0;
            while (index < appBlocks.size()
                    && UtubotChangelog.compareVersions(appBlocks.get(index).version, installedVersion) > 0) {
                index++;
            }
            appBlocks.add(index, new Block(installedVersion,
                    heading(installedVersion, 0, zone, installedVersion, labels),
                    Collections.singletonList(new String[]{null, labels.noNotes})));
        }

        List<Block> serverBlocks = new ArrayList<>();
        for (Entry entry : backend == null ? Collections.<Entry>emptyList() : backend) {
            List<String[]> lines = UtubotChangelog.visibleLines(entry);
            if (lines.isEmpty()) {
                continue;
            }
            serverBlocks.add(new Block(entry.version, heading(entry.version, entry.atMs, zone, "", labels), lines));
        }

        String updateLabel = "";
        if (!newerVersion.isEmpty()) {
            updateLabel = String.format(labels.update, newerVersion);
        } else if (!installedVersion.isEmpty()) {
            String newest = null;
            for (Block block : appBlocks) {
                if (UtubotChangelog.compareVersions(block.version, installedVersion) > 0
                        && (newest == null || UtubotChangelog.compareVersions(block.version, newest) > 0)) {
                    newest = block.version;
                }
            }
            if (newest != null) {
                updateLabel = String.format(labels.update, newest);
            }
        }

        int versions = appBlocks.size() + serverBlocks.size();
        if (versions == 0) {
            return new UtubotWhatsNewPage("", "", 0, updateLabel);
        }

        List<String> parts = new ArrayList<>();
        for (Block block : appBlocks) {
            parts.add(blockText(block));
        }
        if (!serverBlocks.isEmpty()) {
            parts.add(labels.server);
            for (Block block : serverBlocks) {
                parts.add(blockText(block));
            }
        }
        String text = join(parts, "\n\n");

        StringBuilder html = new StringBuilder();
        html.append("<div style=\"font-size:1.25em\">");
        if (!updateLabel.isEmpty()) {
            html.append("<p><a href=\"").append(UPDATE_LINK).append("\">")
                    .append(TextUtils.htmlEncode(updateLabel)).append("</a></p>");
        }
        for (Block block : appBlocks) {
            appendBlockHtml(html, block);
        }
        if (!serverBlocks.isEmpty()) {
            html.append("<h2>").append(TextUtils.htmlEncode(labels.server)).append("</h2>");
            for (Block block : serverBlocks) {
                appendBlockHtml(html, block);
            }
        }
        html.append("</div>");

        return new UtubotWhatsNewPage(html.toString(), text, versions, updateLabel);
    }

    private static String heading(String version, long atMs, TimeZone zone, String installed, Labels labels) {
        StringBuilder heading = new StringBuilder(version);
        String time = UtubotChangelog.formatTime(atMs, zone);
        if (!time.isEmpty()) {
            heading.append(" \u00b7 ").append(time);
        }
        if (!installed.isEmpty()) {
            if (version.equals(installed)) {
                heading.append(" \u00b7 ").append(labels.installed);
            } else if (UtubotChangelog.compareVersions(version, installed) > 0) {
                heading.append(" \u00b7 ").append(labels.notInstalled);
            }
        }
        return heading.toString();
    }

    private static String blockText(Block block) {
        StringBuilder text = new StringBuilder(block.heading);
        for (String[] line : block.lines) {
            text.append("\n- ");
            if (line[0] != null) {
                text.append(line[0]).append(": ");
            }
            text.append(line[1]);
        }
        return text.toString();
    }

    private static void appendBlockHtml(StringBuilder html, Block block) {
        html.append("<h3>").append(TextUtils.htmlEncode(block.heading)).append("</h3><ul>");
        for (String[] line : block.lines) {
            html.append("<li>");
            if (line[0] != null) {
                html.append("<b>").append(TextUtils.htmlEncode(line[0])).append(":</b> ");
            }
            html.append(TextUtils.htmlEncode(line[1]));
            html.append("</li>");
        }
        html.append("</ul>");
    }

    private static String join(List<String> parts, String separator) {
        StringBuilder joined = new StringBuilder();
        for (int i = 0; i < parts.size(); i++) {
            if (i > 0) {
                joined.append(separator);
            }
            joined.append(parts.get(i));
        }
        return joined.toString();
    }

    private static final class Block {
        final String version;
        final String heading;
        final List<String[]> lines;

        Block(String version, String heading, List<String[]> lines) {
            this.version = version;
            this.heading = heading;
            this.lines = lines;
        }
    }
}
