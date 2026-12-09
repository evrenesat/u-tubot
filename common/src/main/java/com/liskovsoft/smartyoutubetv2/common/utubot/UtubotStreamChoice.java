package com.liskovsoft.smartyoutubetv2.common.utubot;

import androidx.annotation.Nullable;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmFormat.Codec;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotRealDebridClient.Stream;

import org.json.JSONException;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.Comparator;
import java.util.List;
import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * The best stream the TV can play, first: {@link #playableScore} orders a list (cached first, a codec this TV decodes, a height the display
 * shows, a bitrate the link carries, then the higher resolution and the larger file), and a {@link Signature} of a stream a viewer picked by
 * hand keeps the same kind of release for the rest of a series ({@link #matchSignature}).
 *
 * <p>The limits are the constants below (and {@code [films]} in the server config for the same numbers on the web page); nothing else is a
 * magic number.
 */
public final class UtubotStreamChoice {
    /** A stream's bitrate may use this share of the link (a stream at 1.5 times its bitrate must fit): above it the stream stalls */
    public static final double SPEED_SHARE = 1 / 1.5;
    /** Bits per second the link is assumed to carry before any measurement or Wi-Fi reading (a 1 Gbit link, 200 Mbit/s) */
    public static final long ASSUMED_BITS_PER_S = 200_000_000L;
    /** A playing stream counts as started after this long without an error (the {@code [films] sticky_after_s} default) */
    public static final int STICKY_AFTER_S = 60;
    /** How long the sticky stream may take to start before the next candidate is tried (the {@code [films] start_timeout_s} default) */
    public static final int START_TIMEOUT_S = 15;

    /** The running time the bitrate check assumes for a film whose length is not known */
    public static final long FILM_SECONDS_DEFAULT = 2 * 60 * 60;
    /** The running time the bitrate check assumes for a series episode whose length is not known */
    public static final long EPISODE_SECONDS_DEFAULT = 45 * 60;

    private static final Pattern EPISODE_NUMBER = Pattern.compile("(?i)s\\d{1,2}\\s?e\\d{1,3}|\\b\\d{1,2}x\\d{2,3}\\b");
    private static final Pattern PACK = Pattern.compile("(?i)(?:complete|season|\\bs\\d{1,2}\\b(?!\\s?e\\d)|\\bs\\d{2}-s\\d{2}\\b|\\bs\\d{1,2}\\s?-\\s?s?\\d{1,2}\\b)");
    private static final Pattern GROUP = Pattern.compile("-([A-Za-z0-9]{2,12})(?=[\\s\\[.]|$)");
    /** Words after a dash in a release name that are a source, not a release group (WEB-DL, WEB-RIP) */
    private static final List<String> NOT_GROUPS = Arrays.asList("DL", "RIP");

    private UtubotStreamChoice() {
    }

    /**
     * The running time in seconds the bitrate check uses: the length the title is known to have (ms, 0 when unknown), else the default of a
     * film or of an episode.
     */
    public static long runningSecondsFor(long knownMs, boolean series) {
        if (knownMs > 0) {
            return knownMs / 1000;
        }

        return series ? EPISODE_SECONDS_DEFAULT : FILM_SECONDS_DEFAULT;
    }

    /**
     * What this TV plays: the display's height, the link it carries ({@link UtubotFilmFormat.Device#linkBitsPerS}, else
     * {@link #ASSUMED_BITS_PER_S}) and the codecs its decoders take
     */
    public static Limits limitsFor(UtubotFilmFormat.Device device) {
        List<Codec> decoded = new ArrayList<>();

        for (Codec codec : Codec.values()) {
            if (codec != Codec.UNKNOWN && device.decodes(codec)) {
                decoded.add(codec);
            }
        }

        long link = device.linkBitsPerS() > 0 ? device.linkBitsPerS() : ASSUMED_BITS_PER_S;

        return new Limits(device.maxHeight(), link, decoded.toArray(new Codec[0]));
    }

    /** The picture's height up to which the TV plays, and the bitrate it can carry, for one stream */
    public static final class Limits {
        public final int maxHeight;
        public final long bitsPerS;
        public final Codec[] decoded;

        public Limits(int maxHeight, long bitsPerS, Codec... decoded) {
            this.maxHeight = maxHeight;
            this.bitsPerS = bitsPerS;
            this.decoded = decoded;
        }

        boolean decodes(Codec codec) {
            if (codec == Codec.UNKNOWN) {
                return true;
            }

            for (Codec c : decoded) {
                if (c == codec) {
                    return true;
                }
            }

            return false;
        }
    }

    /**
     * The playable score of a stream: a list of the parts, larger is better, compared part by part ({@link #compare}). Parts, in order: cached
     * before uncached; a codec it decodes (HEVC 10 bit and AV1 count only when their decoder exists); a height the display shows; a bitrate
     * under the link's share; and the resolution, higher first. The size is the next tie-breaker, largest first ({@link #compare}).
     */
    public static List<Integer> playableScore(Stream stream, Limits limits, long episodeSeconds) {
        List<Integer> score = new ArrayList<>();
        score.add(stream.isUncached() ? 0 : 1);
        score.add(limits.decodes(stream.format.codec) ? 1 : 0);
        score.add(stream.resolution > 0 && stream.resolution <= limits.maxHeight ? 1 : 0);
        score.add(fitsBitrate(stream, limits, episodeSeconds) ? 1 : 0);
        score.add(stream.resolution);

        return score;
    }

    /** Whether the stream's average bitrate (size over duration) is under the link's share; unknown size or duration counts as fitting */
    public static boolean fitsBitrate(Stream stream, Limits limits, long episodeSeconds) {
        long size = stream.shownSizeBytes();

        if (size <= 0 || episodeSeconds <= 0) {
            return true;
        }

        double bitsPerS = size * 8.0 / episodeSeconds;

        return bitsPerS <= limits.bitsPerS * SPEED_SHARE;
    }

    /** Orders by {@link #playableScore}: higher parts first, then the larger file first among equals, then the list order */
    public static int compare(Stream a, Stream b, Limits limits, long episodeSeconds) {
        List<Integer> sa = playableScore(a, limits, episodeSeconds);
        List<Integer> sb = playableScore(b, limits, episodeSeconds);

        for (int i = 0; i < sa.size(); i++) {
            int c = Integer.compare(sb.get(i), sa.get(i));

            if (c != 0) {
                return c;
            }
        }

        return Long.compare(b.shownSizeBytes(), a.shownSizeBytes());
    }

    /** The streams ordered by {@link #compare}; the input is not changed */
    public static List<Stream> ranked(List<Stream> streams, Limits limits, long episodeSeconds) {
        List<Stream> copy = new ArrayList<>(streams);
        Comparator<Stream> order = (a, b) -> compare(a, b, limits, episodeSeconds);
        Collections.sort(copy, order);

        return copy;
    }

    /**
     * What a played stream is, for the rest of its series: the addon and debrid provider, the resolution class, the codec, the release
     * group, the file name pattern with the episode number masked, whether it is a season pack, and whether a viewer picked it by hand
     * ({@code manual}; an automatic one is kept only while no taller playable stream exists, see {@link #outranks}).
     */
    public static final class Signature {
        public final String addon;
        public final String provider;
        public final int resolution;
        public final String codec;
        public final String group;
        public final String pattern;
        public final boolean pack;
        public final boolean manual;

        public Signature(String addon, String provider, int resolution, String codec, String group, String pattern, boolean pack,
                boolean manual) {
            this.addon = addon == null ? "" : addon;
            this.provider = provider == null ? "" : provider;
            this.resolution = resolution;
            this.codec = codec == null ? "" : codec;
            this.group = group == null ? "" : group;
            this.pattern = pattern == null ? "" : pattern;
            this.pack = pack;
            this.manual = manual;
        }

        /** The stream's automatic signature; the addon's id is the one its name carries ({@code addon} as given) */
        public static Signature of(Stream stream, String addon) {
            return of(stream, addon, false);
        }

        /** The stream's signature, {@code manual} when a viewer picked the stream from the list */
        public static Signature of(Stream stream, String addon, boolean manual) {
            String label = stream.name == null ? "" : stream.name;
            String codec = stream.format.codecLabel();

            return new Signature(addon, provider(label), stream.resolution, codec, group(label), mask(fileName(label)), isPack(label), manual);
        }

        public JSONObject toJson() {
            try {
                return new JSONObject().put("addon", addon).put("provider", provider).put("resolution", resolution).put("codec", codec)
                        .put("group", group).put("pattern", pattern).put("pack", pack).put("manual", manual);
            } catch (JSONException e) {
                throw new IllegalStateException(e);
            }
        }

        /** Null for a signature that is not a JSON object of the known keys */
        @Nullable
        public static Signature fromJson(@Nullable JSONObject json) {
            if (json == null) {
                return null;
            }

            return new Signature(json.optString("addon", ""), json.optString("provider", ""), json.optInt("resolution", 0),
                    json.optString("codec", ""), json.optString("group", ""), json.optString("pattern", ""), json.optBoolean("pack", false),
                    json.optBoolean("manual", false));
        }

        @Override
        public boolean equals(Object other) {
            if (!(other instanceof Signature)) {
                return false;
            }

            Signature o = (Signature) other;

            return addon.equals(o.addon) && provider.equals(o.provider) && resolution == o.resolution && codec.equals(o.codec)
                    && group.equals(o.group) && pattern.equals(o.pattern) && pack == o.pack && manual == o.manual;
        }

        @Override
        public int hashCode() {
            return java.util.Objects.hash(addon, provider, resolution, codec, group, pattern, pack, manual);
        }
    }

    /** The release text of a stream's label: the label without its provider marker ("[RD+]") and its size mark, trimmed */
    static String fileName(String label) {
        return label.replaceAll("\\[[^\\]]*\\]", " ").replaceAll("\\s+", " ").trim();
    }

    /** The debrid marker of a Torrentio-style name ("[RD+]" cached, "[RD download]" not); empty when none */
    static String provider(String name) {
        Matcher matcher = Pattern.compile("\\[\\s*([A-Za-z]{1,4})\\s*(\\+|download)\\s*\\]", Pattern.CASE_INSENSITIVE).matcher(name);

        return matcher.find() ? matcher.group(1).toUpperCase(Locale.US) + matcher.group(2) : "";
    }

    /** The release group: the tag after the last dash of the file name (before the extension); empty when none */
    static String group(String name) {
        Matcher matcher = GROUP.matcher(fileName(name));
        String group = "";

        while (matcher.find()) {
            String candidate = matcher.group(1);

            if (!NOT_GROUPS.contains(candidate.toUpperCase(Locale.US))) {
                group = candidate;
            }
        }

        return group;
    }

    /** The file name with the episode number masked, so E21 and E22 share a pattern; spaces and dots kept as they are */
    static String mask(String name) {
        return EPISODE_NUMBER.matcher(name).replaceAll("S##E##");
    }

    /** A season or complete pack: the name names a season (not one episode) */
    static boolean isPack(String name) {
        return PACK.matcher(name).find() && !EPISODE_NUMBER.matcher(name).find();
    }

    /**
     * Whether a stored automatic signature is overruled: a cached stream this TV decodes is taller than the signature's resolution. A manual
     * signature is never overruled.
     */
    public static boolean outranks(List<Stream> streams, Signature stored, Limits limits) {
        if (stored.manual) {
            return false;
        }

        for (Stream stream : streams) {
            if (!stream.isUncached() && stream.format != null && limits.decodes(stream.format.codec) && stream.resolution > stored.resolution) {
                return true;
            }
        }

        return false;
    }

    /**
     * The stored signature's best match in a list, or null when none fits. Exact first (addon, provider and group all equal), then resolution,
     * codec and provider; a pack only matches a pack and an episode only an episode. Within one level the list order (playable first) wins.
     */
    @Nullable
    public static Stream matchSignature(List<Stream> streams, Signature wanted, String addon) {
        Stream loose = null;

        for (Stream stream : streams) {
            if (stream.isUncached() || stream.format == null) {
                continue;
            }

            Signature got = Signature.of(stream, addon);

            if (got.pack != wanted.pack) {
                continue;
            }

            if (got.addon.equals(wanted.addon) && got.provider.equals(wanted.provider) && got.group.equals(wanted.group)
                    && !wanted.group.isEmpty()) {
                return stream;
            }

            if (loose == null && got.resolution == wanted.resolution && got.codec.equals(wanted.codec) && got.provider.equals(wanted.provider)) {
                loose = stream;
            }
        }

        return loose;
    }
}
