package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;
import android.media.MediaCodecInfo;
import android.media.MediaCodecList;
import android.os.Build;
import android.util.DisplayMetrics;
import android.view.Display;
import android.view.WindowManager;

import androidx.annotation.Nullable;

import com.liskovsoft.sharedutils.mylogger.Log;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmFormat.Codec;

import org.json.JSONException;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.EnumSet;
import java.util.HashMap;
import java.util.Iterator;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * What this TV plays, from Android's own answers: the decoders (MediaCodecList, the tallest picture each codec and bit depth takes), the
 * display (its tallest supported mode and Display.HdrCapabilities) and the link (measured by {@link UtubotLinkSpeed}, else assumed fast).
 * The hardware is read once per app start and logged in one line; the link and the heights a viewer's TV failed at are read on creation.
 */
public final class UtubotFilmDevice implements UtubotFilmFormat.Device {
    private static final String TAG = UtubotFilmDevice.class.getSimpleName();
    private static final String MIME_HEVC = "video/hevc";
    private static final String MIME_AVC = "video/avc";
    private static final String MIME_AV1 = "video/av01";
    private static final String MIME_DOLBY_VISION = "video/dolby-vision";
    /** The pictures a height is tested at, tallest first: the decoder's and the display's sizes at each height */
    private static final int[][] LADDER = {{3840, 2160}, {1920, 1080}, {1280, 720}, {720, 480}};
    /** Profiles that decode 10 bit: HEVC Main 10 (and its HDR10 and HDR10+ forms), AVC High 10, AV1 Main 10 */
    private static final int[] HEVC_10_BIT = {2, 0x1000, 0x2000};
    private static final int[] AVC_10_BIT = {8};
    private static final int[] AV1_10_BIT = {0x1000};

    private static volatile Probe sProbe;

    private final Probe mProbe;
    private final Map<String, Integer> mMisses;
    private final long mLinkBitsPerS;

    public UtubotFilmDevice(Context context) {
        mProbe = probe(context.getApplicationContext());
        UtubotSettings settings = UtubotSettings.instance(context);
        mMisses = parseMisses(settings.getFilmsHeightMisses());
        mLinkBitsPerS = settings.getFilmsLinkBitsPerS();
    }

    @Override
    public boolean decodes(UtubotFilmFormat.Codec codec) {
        switch (codec) {
            case HEVC:
            case H264:
            case AV1:
                return mProbe.decoders.contains(codec);
            default:
                return true;
        }
    }

    @Override
    public boolean decodesDolbyVision() {
        return mProbe.dolbyVision;
    }

    @Override
    public boolean displaysHdr10() {
        return mProbe.hdr10;
    }

    /** The tallest picture the TV shows with the codec at the bit depth: the lesser of its display and decoder, less a height it failed at */
    @Override
    public int maxHeight(Codec codec, int bitDepth) {
        if (!decodes(codec)) {
            return 0;
        }

        String key = key(codec, bitDepth);
        int height = mProbe.heights.containsKey(key) ? mProbe.heights.get(key) : 0;

        if (mProbe.displayHeight > 0) {
            height = Math.min(height, mProbe.displayHeight);
        }

        Integer failed = mMisses.get(key);

        return failed == null ? height : Math.min(height, lowerHeight(failed));
    }

    @Override
    public long linkBitsPerS() {
        return mLinkBitsPerS;
    }

    public String describe() {
        return "hevc=" + decodes(Codec.HEVC) + " avc=" + decodes(Codec.H264) + " av1=" + decodes(Codec.AV1) + " dolbyVisionDecoder="
                + mProbe.dolbyVision + " displayHdr10=" + mProbe.hdr10;
    }

    /**
     * Records that a stream of the codec and bit depth did not start at this height: the next picture on this TV is one step lower.
     * A viewer's TV that failed at 2160 gets 1080 next time.
     */
    public static void recordMiss(Context context, Codec codec, int bitDepth, int height) {
        if (codec == Codec.UNKNOWN || height <= 0) {
            return;
        }

        UtubotSettings settings = UtubotSettings.instance(context);
        Map<String, Integer> misses = parseMisses(settings.getFilmsHeightMisses());
        String key = key(codec, bitDepth);
        Integer known = misses.get(key);

        misses.put(key, known == null ? height : Math.min(known, height));
        settings.setFilmsHeightMisses(toJson(misses));
        Log.i(TAG, "UtubotStreams: " + key + " did not start at " + height + "p, the next pick is lower");
    }

    /** The height a picture one step lower than {@code height}: 2160 gives 1080, 480 gives 0 (no picture below) */
    static int lowerHeight(int height) {
        for (int[] step : LADDER) {
            if (step[1] < height) {
                return step[1];
            }
        }

        return 0;
    }

    static String key(Codec codec, int bitDepth) {
        return codec.name() + (bitDepth >= 10 ? "/10" : "/8");
    }

    private static Probe probe(Context context) {
        if (sProbe == null) {
            synchronized (UtubotFilmDevice.class) {
                if (sProbe == null) {
                    sProbe = new Probe(context);
                }
            }
        }

        return sProbe;
    }

    private static Map<String, Integer> parseMisses(String json) {
        Map<String, Integer> misses = new HashMap<>();

        try {
            JSONObject object = new JSONObject(json == null ? "{}" : json);

            for (Iterator<String> keys = object.keys(); keys.hasNext(); ) {
                String key = keys.next();
                misses.put(key, object.optInt(key, 0));
            }
        } catch (JSONException e) {
            return misses;
        }

        return misses;
    }

    private static String toJson(Map<String, Integer> misses) {
        JSONObject object = new JSONObject();

        try {
            for (Map.Entry<String, Integer> entry : misses.entrySet()) {
                object.put(entry.getKey(), entry.getValue());
            }
        } catch (JSONException e) {
            return "{}";
        }

        return object.toString();
    }

    /** The hardware and display answers, read once per app start */
    private static final class Probe {
        final Set<Codec> decoders = EnumSet.noneOf(Codec.class);
        final Map<String, Integer> heights = new HashMap<>();
        final int displayHeight;
        final boolean dolbyVision;
        final boolean hdr10;
        final List<String> hdrTypes;

        Probe(Context context) {
            List<String> seen = new ArrayList<>();
            boolean hevc = false;

            for (MediaCodecInfo info : codecInfos()) {
                for (String type : info.getSupportedTypes()) {
                    Codec codec = codecOf(type);

                    if (codec == Codec.UNKNOWN) {
                        continue;
                    }

                    decoders.add(codec);
                    MediaCodecInfo.CodecCapabilities caps = info.getCapabilitiesForType(type);
                    int height = tallest(caps.getVideoCapabilities());
                    raise(key(codec, 8), height);

                    if (supportsTenBit(codec, caps)) {
                        raise(key(codec, 10), height);
                    }

                    hevc |= codec == Codec.HEVC;
                    seen.add(info.getName() + "=" + type.replace("video/", ""));
                }
            }

            displayHeight = displayHeight(context);
            dolbyVision = decoders.isEmpty() ? false : hasMime(MIME_DOLBY_VISION);
            hdrTypes = hdrTypes(context);
            hdr10 = hdrTypes.contains("HDR10") || hdrTypes.contains("HLG") || hdrTypes.contains("DV");

            Log.i(TAG, "UtubotStreams: device maxHeight=" + (displayHeight > 0 ? displayHeight : UtubotStreamChoice.TOP_HEIGHT)
                    + " codecs=" + describeCodecs() + " hdr=" + hdrTypes + " link=" + UtubotStreamChoice.ASSUMED_BITS_PER_S + "bps (assumed until measured)"
                    + " hevc=" + hevc + " decoders=" + seen.size());
        }

        private void raise(String key, int height) {
            Integer known = heights.get(key);

            if (known == null || height > known) {
                heights.put(key, height);
            }
        }

        private String describeCodecs() {
            List<String> parts = new ArrayList<>();

            for (Codec codec : Codec.values()) {
                if (codec != Codec.UNKNOWN && decoders.contains(codec)) {
                    parts.add(codec.name() + ":" + heights.get(key(codec, 8)) + "/" + heights.get(key(codec, 10)));
                }
            }

            return parts.toString();
        }

        private boolean hasMime(String mime) {
            for (MediaCodecInfo info : codecInfos()) {
                for (String type : info.getSupportedTypes()) {
                    if (type.equalsIgnoreCase(mime)) {
                        return true;
                    }
                }
            }

            return false;
        }

        private static List<MediaCodecInfo> codecInfos() {
            List<MediaCodecInfo> infos = new ArrayList<>();

            try {
                for (MediaCodecInfo info : new MediaCodecList(MediaCodecList.REGULAR_CODECS).getCodecInfos()) {
                    if (!info.isEncoder()) {
                        infos.add(info);
                    }
                }
            } catch (RuntimeException e) {
                return infos;
            }

            return infos;
        }

        private static Codec codecOf(String mime) {
            if (MIME_HEVC.equalsIgnoreCase(mime)) {
                return Codec.HEVC;
            } else if (MIME_AVC.equalsIgnoreCase(mime)) {
                return Codec.H264;
            } else if (MIME_AV1.equalsIgnoreCase(mime)) {
                return Codec.AV1;
            }

            return Codec.UNKNOWN;
        }

        /** The tallest of the ladder's pictures the decoder takes; 0 when it takes none of them */
        private static int tallest(@Nullable MediaCodecInfo.VideoCapabilities video) {
            if (video == null) {
                return 0;
            }

            for (int[] step : LADDER) {
                if (video.isSizeSupported(step[0], step[1])) {
                    return step[1];
                }
            }

            return 0;
        }

        /** A 10 bit profile of the codec is listed; a list that names no profile at all is taken as capable */
        private static boolean supportsTenBit(Codec codec, MediaCodecInfo.CodecCapabilities caps) {
            MediaCodecInfo.CodecProfileLevel[] levels = caps.profileLevels;

            if (levels == null || levels.length == 0) {
                return true;
            }

            int[] ten = codec == Codec.HEVC ? HEVC_10_BIT : codec == Codec.H264 ? AVC_10_BIT : AV1_10_BIT;

            for (MediaCodecInfo.CodecProfileLevel level : levels) {
                for (int profile : ten) {
                    if (level.profile == profile) {
                        return true;
                    }
                }
            }

            return false;
        }

        private static int displayHeight(Context context) {
            WindowManager windowManager = (WindowManager) context.getSystemService(Context.WINDOW_SERVICE);
            Display display = windowManager == null ? null : windowManager.getDefaultDisplay();

            if (display == null) {
                return 0;
            }

            int tallest = 0;

            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
                for (Display.Mode mode : display.getSupportedModes()) {
                    tallest = Math.max(tallest, mode.getPhysicalHeight());
                }

                tallest = Math.max(tallest, display.getMode().getPhysicalHeight());
            }

            if (tallest == 0) {
                DisplayMetrics metrics = new DisplayMetrics();
                display.getRealMetrics(metrics);
                tallest = Math.min(metrics.widthPixels, metrics.heightPixels);
            }

            return tallest;
        }

        private static List<String> hdrTypes(Context context) {
            List<String> types = new ArrayList<>();
            WindowManager windowManager = (WindowManager) context.getSystemService(Context.WINDOW_SERVICE);
            Display display = windowManager == null ? null : windowManager.getDefaultDisplay();
            Display.HdrCapabilities capabilities = display == null ? null : display.getHdrCapabilities();

            if (capabilities == null) {
                return types;
            }

            for (int type : capabilities.getSupportedHdrTypes()) {
                if (type == Display.HdrCapabilities.HDR_TYPE_HDR10) {
                    types.add("HDR10");
                } else if (type == Display.HdrCapabilities.HDR_TYPE_HLG) {
                    types.add("HLG");
                } else if (type == Display.HdrCapabilities.HDR_TYPE_DOLBY_VISION) {
                    types.add("DV");
                }
            }

            return types;
        }
    }
}
