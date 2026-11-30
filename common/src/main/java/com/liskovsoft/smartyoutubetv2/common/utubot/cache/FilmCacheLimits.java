package com.liskovsoft.smartyoutubetv2.common.utubot.cache;

/**
 * The size rules of the film cache: the hard cap per storage, the free space that is always left on the device, and whether a whole
 * film fits.
 */
public final class FilmCacheLimits {
    public static final long GIB = 1024L * 1024L * 1024L;
    /** Always left free on the volume that holds the cache */
    public static final long MIN_FREE_BYTES = GIB;
    /** The internal buffer (no USB stick): a share of the free space, between a floor that holds minutes of a 4K stream and a ceiling */
    public static final long INTERNAL_MAX_CAP_BYTES = 8 * GIB;
    public static final long INTERNAL_FLOOR_BYTES = 6 * GIB;
    public static final int INTERNAL_FREE_PERCENT = 15;
    /** The part of the cap the read-ahead window may take when the whole film does not fit */
    public static final int WINDOW_PERCENT = 75;
    /** The size setting that means "a share of the volume" (the default) */
    public static final int AUTO_GB = 0;
    public static final int DEFAULT_CAP_GB = AUTO_GB;
    public static final int AUTO_VOLUME_PERCENT = 80;
    public static final int[] CAP_CHOICES_GB = {10, 25, 50, 100, 200, 400};

    private FilmCacheLimits() {
    }

    /** The cap on a removable volume: the setting, or 80 % of the volume's total size when it is on auto (the default) */
    public static long removableCapBytes(int settingGb, long volumeTotalBytes) {
        return settingGb <= AUTO_GB ? volumeTotalBytes * AUTO_VOLUME_PERCENT / 100 : settingGb * GIB;
    }

    /** The cap of the internal buffer: 15 % of the free space, at most 8 GB, at least 6 GB (the free-space reserve still wins, see effectiveCap) */
    public static long internalCapBytes(long freeBytes) {
        return Math.max(INTERNAL_FLOOR_BYTES, Math.min(INTERNAL_MAX_CAP_BYTES, freeBytes / 100 * INTERNAL_FREE_PERCENT));
    }

    /** How much of the film is fetched ahead when the whole file does not fit */
    public static long windowBytes(long effectiveCapBytes) {
        return effectiveCapBytes / 100 * WINDOW_PERCENT;
    }

    /**
     * What the cache may hold now: the cap, and never more than the cache's own bytes plus the free space above the reserve, so the
     * device keeps its free space whatever else fills the volume.
     */
    public static long effectiveCap(long capBytes, long usedBytes, long freeBytes, long minFreeBytes) {
        long roomForCache = usedBytes + Math.max(0, freeBytes - minFreeBytes);

        return Math.max(0, Math.min(capBytes, roomForCache));
    }

    /** The whole file can live in the cache next to the reserve */
    public static boolean fitsWhole(long sizeBytes, long effectiveCapBytes) {
        return sizeBytes > 0 && sizeBytes <= effectiveCapBytes;
    }
}
