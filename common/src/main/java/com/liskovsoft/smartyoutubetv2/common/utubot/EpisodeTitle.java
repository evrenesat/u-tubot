package com.liskovsoft.smartyoutubetv2.common.utubot;

import androidx.annotation.Nullable;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * The title of an episode for the player, the details screen and the phone: "Stargate SG-1 · S01E22 · Within the Serpents Grasp".
 *
 * <p>The episode name comes from the catalogue first; when that has none, the release's file name is read after its SxxEyy tag, and when
 * that has none either the name is left out.
 */
public final class EpisodeTitle {
    public static final String SEPARATOR = " · ";
    private static final Pattern WHITESPACE = Pattern.compile("\\s+");
    private static final Pattern CODE = Pattern.compile("(?i)(?<![a-z0-9])s(\\d{1,2})[ ._-]?e(\\d{1,3})(?![0-9])");
    private static final Pattern RELEASE_TOKEN = Pattern.compile(
            "(?i)(2160p|1440p|1080p|720p|576p|480p|4k|uhd|web|webrip|web-dl|webdl|bluray|blu-ray|brrip|bdrip|hdtv|pdtv|dvdrip|"
                    + "x26[45]|h\\.?26[45]|hevc|xvid|remux|hdr|dv|proper|repack|internal|multi|dual|ddp?\\d*|dts|aac|ac3|atmos|truehd|"
                    + "flux|amzn|nf|hmax|dsnp|atvp|\\[.*|\\(.*|-.*)");

    private EpisodeTitle() {
    }

    /**
     * "Series · S01E22 · Episode title": the series name, the zero-padded code and the episode name, each left out when empty, with no
     * double spaces. A season 0 episode is "S00E03".
     */
    public static String format(@Nullable String series, int season, int episode, @Nullable String episodeName) {
        List<String> parts = new ArrayList<>();
        String name = clean(series);
        String code = code(season, episode);
        String title = clean(episodeName);

        if (!name.isEmpty()) {
            parts.add(name);
        }

        if (!code.isEmpty()) {
            parts.add(code);
        }

        if (!title.isEmpty()) {
            parts.add(title);
        }

        return String.join(SEPARATOR, parts);
    }

    /** "S01E22" for a season and an episode number, empty when the episode number is unknown */
    static String code(int season, int episode) {
        if (episode <= 0) {
            return "";
        }

        return String.format(Locale.US, "S%02dE%02d", Math.max(0, season), episode);
    }

    /**
     * The episode name a release file name carries after its SxxEyy tag: "Stargate.SG-1.S01E22.Within.the.Serpents.Grasp.1080p.BluRay" gives
     * "Within the Serpents Grasp"; empty when the tag is another episode's, or no name follows it.
     */
    public static String fromFileName(@Nullable String fileName, int season, int episode) {
        if (fileName == null || fileName.isEmpty()) {
            return "";
        }

        Matcher code = CODE.matcher(fileName);

        while (code.find()) {
            if (Integer.parseInt(code.group(1)) == season && Integer.parseInt(code.group(2)) == episode) {
                return cleanFileName(fileName.substring(code.end()));
            }
        }

        return "";
    }

    /** The episode name: the catalogue's when it has one, else the file name's */
    public static String resolve(@Nullable String catalogue, @Nullable String fileName, int season, int episode) {
        String name = clean(catalogue);

        return name.isEmpty() ? fromFileName(fileName, season, episode) : name;
    }

    /**
     * The fallback chain: the series meta in memory, the name this TV kept before, the server (asked and then kept), the file name. The
     * first non-empty name wins; the server is asked only when the three before it gave none. A server failure is {@code null} from
     * {@code server} and counts as no name.
     */
    public static String chain(@Nullable String inMemory, @Nullable String kept, Lookup server, @Nullable String fileName, int season,
                               int episode) {
        String name = clean(inMemory);

        if (name.isEmpty()) {
            name = clean(kept);
        }

        if (name.isEmpty() && server != null) {
            name = clean(server.find());
        }

        return name.isEmpty() ? fromFileName(fileName, season, episode) : name;
    }

    /** The server's answer for an episode's name; null when the server could not answer */
    public interface Lookup {
        @Nullable
        String find();
    }

    private static String cleanFileName(String rest) {
        List<String> words = new ArrayList<>();

        for (String token : rest.split("[._\\s]+")) {
            if (token.isEmpty()) {
                continue;
            }

            if (RELEASE_TOKEN.matcher(token).lookingAt()) {
                break;
            }

            words.add(token);
        }

        return clean(String.join(" ", words));
    }

    private static String clean(@Nullable String text) {
        return text == null ? "" : WHITESPACE.matcher(text.replace('\n', ' ')).replaceAll(" ").trim();
    }
}
