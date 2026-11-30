package com.liskovsoft.smartyoutubetv2.common.utubot.cache;

/**
 * The size rules of the film cache: the hard cap per storage, the free space that is always left on the device, and whether a whole
 * film fits.
 */
public final class FilmCacheLimits {
    public static final long GIB = 1024L * 1024L * 1024L;
    /** Always left free on the volume that holds the cache */
    public static final long MIN_FREE_BYTES = GIB;
    /** The internal storage of a TV is small: its cap stays under this whatever the setting says */
    public static final long INTERNAL_MAX_CAP_BYTES = 2 * GIB;
    public static final int DEFAULT_CAP_GB = 100;
    public static final int[] CAP_CHOICES_GB = {10, 25, 50, 100, 200, 400};

    private FilmCacheLimits() {
    }

    /** The cap of a storage: the setting on a removable volume, the smaller internal cap otherwise */
    public static long capBytes(boolean removable, int settingGb) {
        long wanted = Math.max(1, settingGb) * GIB;

        return removable ? wanted : Math.min(wanted, INTERNAL_MAX_CAP_BYTES);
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
