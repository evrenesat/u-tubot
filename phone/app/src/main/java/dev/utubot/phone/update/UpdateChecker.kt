package dev.utubot.phone.update

import okhttp3.HttpUrl
import okhttp3.OkHttpClient
import okhttp3.Request
import java.io.IOException

/** Fetches and validates `<server>/app/phone.json`; the feed carries no secrets, so no token is sent. */
class UpdateChecker(private val http: OkHttpClient) {
    fun fetch(server: HttpUrl): UpdateFeed {
        val url = server.resolve("app/phone.json") ?: throw IOException("Bad server address")
        val request = Request.Builder().url(url).header("Cache-Control", "no-cache").build()
        http.newCall(request).execute().use { response ->
            if (!response.isSuccessful) throw IOException("Feed HTTP ${response.code}")
            return parseUpdateFeed(response.body?.string().orEmpty())
        }
    }
}
