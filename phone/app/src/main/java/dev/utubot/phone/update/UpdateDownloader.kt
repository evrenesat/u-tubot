package dev.utubot.phone.update

import okhttp3.HttpUrl
import okhttp3.OkHttpClient
import okhttp3.Request
import java.io.File
import java.io.IOException
import java.io.InputStream
import java.io.OutputStream
import java.io.RandomAccessFile
import java.util.UUID
import java.security.MessageDigest

/**
 * Downloads the APK named by a verified feed into [dir], checks it against the feed, and keeps only the newest file.
 * One download at a time: a process-wide mutex plus a lock file in [dir], so the periodic, first and manual checks queue.
 */
class UpdateDownloader(private val http: OkHttpClient) {
    /** Downloads [feed] unless a verified copy is already in [dir]; a caller that queued behind another download reuses its file. */
    fun download(server: HttpUrl, feed: UpdateFeed, dir: File, onPercent: (Int) -> Unit): File = withDownloadLock(dir) {
        cached(dir, feed)?.let { return@withDownloadLock it }
        dir.mkdirs()
        val part = File(dir, "${feed.file}.${UUID.randomUUID()}.part")
        val target = File(dir, feed.file)
        val url = server.resolve("app/${feed.file}") ?: throw IOException("Bad server address")
        try {
            http.newCall(Request.Builder().url(url).build()).execute().use { response ->
                if (!response.isSuccessful) throw IOException("Download HTTP ${response.code}")
                val body = response.body ?: throw IOException("Empty download")
                part.outputStream().use { out ->
                    body.byteStream().use { input -> copy(input, out, feed.size, onPercent) }
                }
            }
            verify(part, feed)?.let { throw IOException(it) }
        } catch (e: IOException) {
            part.delete()
            throw e
        }
        if (!part.renameTo(target)) {
            part.delete()
            throw IOException("Could not keep the download")
        }
        dir.listFiles()?.filter { it.name != target.name && it.name != LOCK_FILE }?.forEach { it.delete() }
        target
    }

    private fun <T> withDownloadLock(dir: File, block: () -> T): T {
        dir.mkdirs()
        synchronized(LOCK) {
            RandomAccessFile(File(dir, LOCK_FILE), "rw").channel.use { channel ->
                channel.lock().use { return block() }
            }
        }
    }

    /** The verified APK already on disk for this feed, or null when it must be downloaded. */
    fun cached(dir: File, feed: UpdateFeed): File? =
        File(dir, feed.file).takeIf { verify(it, feed) == null }

    private fun copy(input: InputStream, out: OutputStream, size: Long, onPercent: (Int) -> Unit) {
        val buffer = ByteArray(BUFFER)
        var total = 0L
        var last = -1
        while (true) {
            val n = input.read(buffer)
            if (n < 0) break
            total += n
            if (total > size) throw IOException("Download is larger than the feed says")
            out.write(buffer, 0, n)
            val percent = (total * 100 / size).toInt()
            if (percent != last) {
                last = percent
                onPercent(percent)
            }
        }
    }

    companion object {
        private const val BUFFER = 64 * 1024
        private const val LOCK_FILE = "download.lock"
        private val LOCK = Any()

        /** Removes every file in [dir]: the APK after an install result, older downloads and partial files. */
        fun clear(dir: File) {
            dir.listFiles()?.filter { it.name != LOCK_FILE }?.forEach { it.delete() }
        }

        /** True when a verified APK for [feed] is already in [dir]; it hashes the file, so call it off the main thread. */
        fun cachedIn(dir: File, feed: UpdateFeed): Boolean = verify(File(dir, feed.file), feed) == null

        /** Null when the file matches the feed's size and sha256; otherwise the reason it is refused. */
        fun verify(file: File, feed: UpdateFeed): String? {
            if (!file.isFile) return "download is missing"
            if (file.length() != feed.size) return "download size does not match the feed"
            val digest = MessageDigest.getInstance("SHA-256")
            file.inputStream().use { input ->
                val buffer = ByteArray(BUFFER)
                while (true) {
                    val n = input.read(buffer)
                    if (n < 0) break
                    digest.update(buffer, 0, n)
                }
            }
            val hex = digest.digest().joinToString("") { "%02x".format(it) }
            return if (hex == feed.sha256) null else "download sha256 does not match the feed"
        }
    }
}
