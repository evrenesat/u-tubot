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
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Which stream of a film or episode plays: the best one this TV and link play. {@link #playableScore} orders a list part by part (cached
 * first, a codec this TV decodes, a height the decoder and display take, a bitrate the measured link carries, then the higher resolution,
 * HDR only on an HDR display, the better source and the larger file). A {@link Signature} of a stream the viewer picked by hand keeps that
 * release for the rest of a series ({@link #matchSignature}); an automatic choice never holds a lower resolution.
 *
 * <p>The numbers are the constants below and the device's own answers ({@link UtubotFilmFormat.Device}); nothing else is a magic number.
 */
public final class UtubotStreamChoice {
    /** The tallest picture a display or decoder can be: 4K UHD. The device answers below this, never above */
    public static final int TOP_HEIGHT = 2160;
    /** A stream's bitrate may use this share of the measured speed; above it the stream stalls */
    public static final double SPEED_SHARE = 0.8;
    /** Bits per second the link is assumed to carry until it is measured (a fast link: 200 Mbit/s), never a low guess */
    public static final long ASSUMED_BITS_PER_S = 200_000_000L;
    /** How long the sticky stream may take to start before the next candidate is tried (the {@code [films] start_timeout_s} default) */
    public static final int START_TIMEOUT_S = 15;

    /** The running time the bitrate check assumes when the length is not known (a 45 minute episode, a 2 hour film is checked by size alone) */
    public static final long EPISODE_SECONDS_DEFAULT = 45 * 60;

    private static final Pattern EPISODE_NUMBER = Pattern.compile("(?i)s\\d{1,2}\\s?e\\d{1,3}|\\b\\d{1,2}x\\d{2,3}\\b");
    private static final Pattern PACK = Pattern.compile("(?i)(?:complete|season|\\bs\\d{1,2}\\b(?!\\s?e\\d)|\\bs\\d{2}-s\\d{2}\\b|\\bs\\d{1,2}\\s?-\\s?s?\\d{1,2}\\b)");
    private static final Pattern GROUP = Pattern.compile("-([A-Za-z0-9]{2,12})(?=[\\s\\[.]|$)");
    private static final Pattern WEBRIP = Pattern.compile("(?i)web-?rip");
    /** Words after a dash in a release name that are a source, not a release group (WEB-DL, WEB-RIP) */
    private static final List<String> NOT_GROUPS = Arrays.asList("DL", "RIP");

    private UtubotStreamChoice() {
    }

    /**
     * What this TV plays: the height it shows and decodes per codec and bit depth, the bitrate its link carries, its HDR and Dolby Vision,
     * and the codecs its decoders take.
     */
    public static Limits limitsFor(UtubotFilmFormat.Device device) {
        List<Codec> decoded = new ArrayList<>();
        Map<String, Integer> heights = new HashMap<>();

        for (Codec codec : Codec.values()) {
            if (codec != Codec.UNKNOWN && device.decodes(codec)) {
                decoded.add(codec);
                heights.put(Limits.key(codec, 8), device.maxHeight(codec, 8));
                heights.put(Limits.key(codec, 10), device.maxHeight(codec, 10));
            }
        }

        return new Limits(heights, device.linkBitsPerS(), device.decodesDolbyVision(), device.displaysHdr10(), decoded.toArray(new Codec[0]));
    }

    /** What this TV plays. It is a device too, so {@link UtubotFilmFormat#verdict} reads its colour. */
    public static final class Limits implements UtubotFilmFormat.Device {
        private final Map<String, Integer> heights;
        private final long bitsPerS;
        private final Codec[] decoded;
        private final boolean dolbyVision;
        private final boolean hdr10;

        /** Every codec given is played up to {@code maxHeight} at both bit depths, with HDR10 shown and no Dolby Vision decoder */
        public Limits(int maxHeight, long bitsPerS, Codec... decoded) {
            this(allHeights(maxHeight, decoded), bitsPerS, false, true, decoded);
        }

        Limits(Map<String, Integer> heights, long bitsPerS, boolean dolbyVision, boolean hdr10, Codec... decoded) {
            this.heights = heights;
            this.bitsPerS = bitsPerS;
            this.dolbyVision = dolbyVision;
            this.hdr10 = hdr10;
            this.decoded = decoded;
        }

        private static Map<String, Integer> allHeights(int maxHeight, Codec... decoded) {
            Map<String, Integer> heights = new HashMap<>();

            for (Codec codec : decoded) {
                heights.put(key(codec, 8), maxHeight);
                heights.put(key(codec, 10), maxHeight);
            }

            return heights;
        }

        static String key(Codec codec, int bitDepth) {
            return codec.name() + (bitDepth >= 10 ? "/10" : "");
        }

        @Override
        public int maxHeight(Codec codec, int bitDepth) {
            Integer height = heights.get(key(codec, bitDepth >= 10 ? 10 : 8));

            return height == null ? 0 : height;
        }

        @Override
        public long linkBitsPerS() {
            return bitsPerS;
        }

        @Override
        public boolean decodes(Codec codec) {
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

        @Override
        public boolean decodesDolbyVision() {
            return dolbyVision;
        }

        @Override
        public boolean displaysHdr10() {
            return hdr10;
        }
    }

    /**
     * The playable score of a stream: a list of the parts, larger is better, compared part by part ({@link #compare}). Parts, in order: cached
     * before uncached; a codec this TV decodes; a picture it can show in colour; a height within the codec's limit; a bitrate under the
     * link's share; the higher resolution; HDR only where the display shows it (SDR first at equal height); the better source (remux or Blu-ray,
     * web-dl, webrip, hdtv); the larger file.
     */
    public static List<Integer> playableScore(Stream stream, Limits limits, long episodeSeconds) {
        List<Integer> score = new ArrayList<>();
        Codec codec = stream.format.codec;
        UtubotFilmFormat.Verdict verdict = stream.format.verdict(limits);

        score.add(stream.isUncached() ? 0 : 1);
        score.add(limits.decodes(codec) ? 1 : 0);
        score.add(verdict != UtubotFilmFormat.Verdict.NO_COLOUR ? 1 : 0);
        score.add(stream.resolution > 0 && stream.resolution <= limits.maxHeight(codec, stream.format.bitDepth) ? 1 : 0);
        score.add(fitsBitrate(stream, limits, episodeSeconds) ? 1 : 0);
        score.add(stream.resolution);
        score.add(verdict == UtubotFilmFormat.Verdict.FULL ? 1 : 0);
        score.add(sourceRank(stream));
        score.add((int) Math.min(Integer.MAX_VALUE, stream.shownSizeBytes() >> 20));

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

    /** The source's rank, higher better: a Remux or a Blu-ray, a WEB-DL, a WEBRip, an HDTV; a cam last */
    static int sourceRank(Stream stream) {
        String source = stream.format.source;

        if ("Remux".equals(source) || "Blu-ray".equals(source)) {
            return 3;
        }

        if ("WEB".equals(source)) {
            return WEBRIP.matcher(stream.name == null ? "" : stream.name).find() ? 1 : 2;
        }

        return "Cam".equals(source) ? -1 : 0;
    }

    /** Orders by {@link #playableScore}: the first part that differs decides, higher first; equal streams keep the list order */
    public static int compare(Stream a, Stream b, Limits limits, long episodeSeconds) {
        List<Integer> sa = playableScore(a, limits, episodeSeconds);
        List<Integer> sb = playableScore(b, limits, episodeSeconds);

        for (int i = 0; i < sa.size(); i++) {
            int c = Integer.compare(sb.get(i), sa.get(i));

            if (c != 0) {
                return c;
            }
        }

        return 0;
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
     * group, the file name pattern with the episode number masked, whether it is a season pack, and whether the viewer picked it by hand.
     */
    public static final class Signature {
        public final String addon;
        public final String provider;
        public final int resolution;
        public final String codec;
        public final String group;
        public final String pattern;
        public final boolean pack;
        /** Picked by the viewer from the list (kept for the series); an automatic choice is never kept at a lower resolution */
        public final boolean manual;

        public Signature(String addon, String provider, int resolution, String codec, String group, String pattern, boolean pack) {
            this(addon, provider, resolution, codec, group, pattern, pack, false);
        }

        public Signature(String addon, String provider, int resolution, String codec, String group, String pattern, boolean pack, boolean manual) {
            this.addon = addon == null ? "" : addon;
            this.provider = provider == null ? "" : provider;
            this.resolution = resolution;
            this.codec = codec == null ? "" : codec;
            this.group = group == null ? "" : group;
            this.pattern = pattern == null ? "" : pattern;
            this.pack = pack;
            this.manual = manual;
        }

        /** The stream's signature; the addon's id is the one its name carries ({@code addon} as given) */
        public static Signature of(Stream stream, String addon) {
            String label = stream.name == null ? "" : stream.name;
            String codec = stream.format.codecLabel();

            return new Signature(addon, provider(label), stream.resolution, codec, group(label), mask(fileName(label)), isPack(label));
        }

        /** The same signature, as the viewer's own pick */
        public Signature byHand() {
            return new Signature(addon, provider, resolution, codec, group, pattern, pack, true);
        }

        public JSONObject toJson() {
            try {
                JSONObject json = new JSONObject().put("addon", addon).put("provider", provider).put("resolution", resolution).put("codec", codec)
                        .put("group", group).put("pattern", pattern).put("pack", pack);

                if (manual) {
                    json.put("manual", true);
                }

                return json;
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
