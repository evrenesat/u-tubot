package com.liskovsoft.smartyoutubetv2.common.utubot;

import androidx.annotation.Nullable;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * The two lines the player shows for a film or an episode: the catalogue title (the IMDb title) on top, and short format chips below. When the
 * catalogue gives no title, the file name is parsed (SxxEyy, 1x02, a year, a quality) as a fallback.
 */
public final class UtubotFilmTitle {
    private UtubotFilmTitle() {
    }

    /** The two lines the player shows for a film */
    public static final class Line {
        public final String main;
        public final String subtitle;

        Line(String main, String subtitle) {
            this.main = main;
            this.subtitle = subtitle;
        }
    }

    private static final String E = "(?![a-z0-9])";
    // "Season 1 Episode 2"
    private static final Pattern SERIES_SEASON = Pattern.compile("(?i)(?<![a-z])season[ ._-]+([0-9]{1,2})[ ._-]+episode[ ._-]+([0-9]{1,3})" + E);
    // "S01E02", "S1 E2"
    private static final Pattern SERIES_SE = Pattern.compile("(?i)(?<![a-z0-9])s([0-9]{1,2})[ ._-]*e([0-9]{1,3})" + E);
    // "1x02"
    private static final Pattern SERIES_X = Pattern.compile("(?<![a-z0-9])([0-9]{1,2})x([0-9]{2,3})" + E);
    // a bare 19xx or 20xx year
    private static final Pattern YEAR = Pattern.compile("(?<![0-9])(19|20)[0-9]{2}" + E);
    // "2160p", "1080p", "1080i", "720p", "576p", "480p"
    private static final Pattern QUALITY = Pattern.compile("(?i)(?<![a-z0-9])(2160|1080|720|576|480)([pi])" + E);

    /**
     * @param catalogueName  the IMDb title from the catalogue, empty when unknown
     * @param catalogueYear  the catalogue year, empty when unknown
     * @param series         a series, not a film
     * @param season         the season (0 for a film)
     * @param episode        the episode (0 for a film)
     * @param episodeTitle   the episode's catalogue title, empty when unknown
     * @param streamName     the file name the stream was opened with
     * @param sizeBytes      the file size, 0 when unknown
     */
    public static Line build(@Nullable String catalogueName, @Nullable String catalogueYear, boolean series, int season, int episode,
                             @Nullable String episodeTitle, @Nullable String streamName, long sizeBytes) {
        String name = catalogueName == null ? "" : catalogueName.trim();
        String year = catalogueYear == null ? "" : catalogueYear.trim();
        String ep = episodeTitle == null ? "" : episodeTitle.trim();

        String main = name.isEmpty() ? parseMainFromName(streamName, series, season, episode) : buildMainTitle(name, year, series, season, episode, ep);
        String subtitle = formatChips(streamName, sizeBytes);

        return new Line(main, subtitle);
    }

    private static String buildMainTitle(String name, String year, boolean series, int season, int episode, String ep) {
        if (!series || season <= 0) {
            return year.isEmpty() ? name : name + " (" + year + ")";
        }

        String code = code(season, episode);

        return ep.isEmpty() ? name + " \u2014 " + code : name + " \u2014 " + code + " \u2014 " + ep;
    }

    private static String parseMainFromName(@Nullable String streamName, boolean series, int season, int episode) {
        String name = streamName == null ? "" : streamName.trim();

        Matcher seasonMatcher = SERIES_SEASON.matcher(name);

        if (seasonMatcher.find()) {
            return withYear(name, normalize(name.substring(0, seasonMatcher.start())) + " \u2014 "
                    + code(number(seasonMatcher.group(1), season), number(seasonMatcher.group(2), episode))
                    + dash(cleanTail(name, seasonMatcher.end())));
        }

        Matcher se = SERIES_SE.matcher(name);

        if (se.find()) {
            return withYear(name, normalize(name.substring(0, se.start())) + " \u2014 "
                    + code(number(se.group(1), season), number(se.group(2), episode))
                    + dash(cleanTail(name, se.end())));
        }

        Matcher x = SERIES_X.matcher(name);

        if (x.find()) {
            return withYear(name, normalize(name.substring(0, x.start())) + " \u2014 "
                    + code(number(x.group(1), season), number(x.group(2), episode))
                    + dash(cleanTail(name, x.end())));
        }

        String cleaned = normalize(stripReleaseTokens(name));
        String year = year(name);

        return cleaned.isEmpty() ? (year.isEmpty() ? "" : year) : (year.isEmpty() ? cleaned : cleaned + " (" + year + ")");
    }

    private static String withYear(String name, String body) {
        String year = year(name);

        return year.isEmpty() ? body : body + " (" + year + ")";
    }

    private static String formatChips(@Nullable String streamName, long sizeBytes) {
        List<String> chips = new ArrayList<>();
        String quality = quality(streamName);

        if (!quality.isEmpty()) {
            chips.add(quality);
        }

        String audio = audio(streamName);

        if (!audio.isEmpty()) {
            chips.add(audio);
        }

        String size = sizeBytes <= 0 ? "" : UtubotRealDebridClient.Stream.formatSize(sizeBytes);

        if (!size.isEmpty()) {
            chips.add(size);
        }

        return String.join(" \u00b7 ", chips);
    }

    private static String audio(@Nullable String name) {
        UtubotFilmFormat format = UtubotFilmFormat.parse(name);

        if (format.audio.isEmpty()) {
            return "";
        }

        return format.channels.isEmpty() ? format.audio : format.audio + " " + format.channels;
    }

    private static String quality(@Nullable String name) {
        if (name == null) {
            return "";
        }

        Matcher matcher = QUALITY.matcher(name);

        return matcher.find() ? matcher.group(1) + matcher.group(2).toLowerCase(Locale.US) : "";
    }

    private static String year(String name) {
        Matcher matcher = YEAR.matcher(name);

        return matcher.find() ? matcher.group() : "";
    }

    private static String cleanTail(String name, int from) {
        String rest = name.substring(from).replaceFirst("(?i)^[ ._-]*(episode|ep[.]?)[ ._-]*\\d+[ .:]*\\s*", "");

        return normalize(stripReleaseTokens(rest));
    }

    /** A parsed episode title, joined to the code with a dash, or empty when the file name had no title after the code */
    private static String dash(String tail) {
        return tail.isEmpty() ? "" : " \u2014 " + tail;
    }

    /** Drop the release quality and year (and everything after the first) so a parsed title keeps the name only */
    private static String stripReleaseTokens(String text) {
        text = text.replaceFirst("(?i)[ ._-]*(?:2160|1080|720|576|480)[pi]\\b.*$", "");
        text = text.replaceFirst("[ ._-]*(?:19|20)[0-9]{2}\\b.*$", "");

        return text;
    }

    private static String normalize(String text) {
        return text.trim().replaceAll("[ ._-]+", " ").trim();
    }

    private static String code(int season, int episode) {
        return String.format(Locale.US, "S%02dE%02d", season, episode);
    }

    private static int number(@Nullable String group, int fallback) {
        return group == null || group.isEmpty() ? fallback : Integer.parseInt(group);
    }
}
