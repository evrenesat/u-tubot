package com.liskovsoft.smartyoutubetv2.common.utubot.cache;

import android.content.Context;
import android.os.Environment;

import androidx.annotation.Nullable;

import java.io.File;
import java.util.ArrayList;
import java.util.List;

/**
 * Where the cache lives: the app's folder on a removable volume (a USB stick or an SD card; no permission is needed for it) when one
 * is mounted, else the app's internal folder, which has a smaller cap.
 */
public final class FilmCacheStorage {
    public static final String DIR_NAME = "film_cache";

    /** A folder the app owns on a storage volume */
    public static final class Volume {
        public final File dir;
        public final boolean removable;
        public final boolean mounted;

        public Volume(@Nullable File dir, boolean removable, boolean mounted) {
            this.dir = dir;
            this.removable = removable;
            this.mounted = mounted;
        }
    }

    public static final class Location {
        public final File dir;
        public final boolean removable;

        Location(File dir, boolean removable) {
            this.dir = dir;
            this.removable = removable;
        }

        @Override
        public boolean equals(Object other) {
            return other instanceof Location && ((Location) other).dir.equals(dir) && ((Location) other).removable == removable;
        }

        @Override
        public int hashCode() {
            return dir.hashCode();
        }
    }

    private FilmCacheStorage() {
    }

    /** The first mounted removable volume, else the internal folder */
    public static Location choose(List<Volume> volumes, File internalParent) {
        for (Volume volume : volumes) {
            if (volume.removable && volume.mounted && volume.dir != null) {
                return new Location(new File(volume.dir, DIR_NAME), true);
            }
        }

        return new Location(new File(internalParent, DIR_NAME), false);
    }

    public static Location choose(Context context) {
        return choose(volumes(context), context.getFilesDir());
    }

    public static List<Volume> volumes(Context context) {
        List<Volume> volumes = new ArrayList<>();

        for (File dir : context.getExternalFilesDirs(null)) {
            if (dir == null) {
                continue;
            }

            boolean mounted = Environment.MEDIA_MOUNTED.equals(stateOf(dir));
            boolean removable = false;

            try {
                removable = Environment.isExternalStorageRemovable(dir);
            } catch (IllegalArgumentException e) {
                // not a storage volume
            }

            volumes.add(new Volume(dir, removable, mounted));
        }

        return volumes;
    }

    private static String stateOf(File dir) {
        try {
            return Environment.getExternalStorageState(dir);
        } catch (IllegalArgumentException e) {
            return Environment.MEDIA_UNKNOWN;
        }
    }
}
