package dev.utubot.phone.net

import dev.utubot.phone.model.EnrollResponse
import dev.utubot.phone.model.PairRequest
import dev.utubot.phone.model.PairResponse
import dev.utubot.phone.model.SettingsHit
import dev.utubot.phone.model.SettingsIndexResponse
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.SerializationException
import kotlinx.serialization.decodeFromString
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.MultipartBody
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.IOException
import java.util.concurrent.TimeUnit

/** What `speech` throws when the server heard nothing; the loop counts a wake word prompt that ends this way as a false trigger. */
const val NO_SPEECH_MESSAGE = "No speech heard"

/**
 * What `POST /v1/speech` answered: the words of the recording and the language the recogniser heard them in
 * (null when it did not say). The language rides with the words to the page, which sends it as the question's
 * `question_language`, so the server answers in the language the question was spoken in (`ai/CONTRACT.md`).
 */
data class Spoken(val text: String, val language: String? = null)

class ApiException(val status: Int?, message: String) : IOException(message)

class UtubotApi(
    server: HttpUrl,
    private val token: String?,
    private val http: OkHttpClient = OkHttpClient.Builder()
        .connectTimeout(10, TimeUnit.SECONDS)
        .readTimeout(15, TimeUnit.SECONDS)
        .build(),
) : PhoneApi {
    private val json = Json { ignoreUnknownKeys = true }
    private val baseUrl = server.withTrailingSlash()

    suspend fun pair(code: String, device: String): PairResponse = withContext(Dispatchers.IO) {
        val body = json.encodeToString(PairRequest(code, device)).toRequestBody(JSON)
        call(request("v1/pair").post(body).build()) { json.decodeFromString(it) }
    }

    suspend fun enroll(link: HttpUrl): EnrollResponse = withContext(Dispatchers.IO) {
        call(Request.Builder().url(link).build()) { json.decodeFromString(it) }
    }

    /**
     * Web sign-in: `POST /v1/web-login` with the bearer token gives a one-time link token; opening
     * `/web-login/<token>` sets the session cookie (and redirects, which is not followed). Returns the Set-Cookie lines.
     */
    suspend fun webSession(): List<String> = withContext(Dispatchers.IO) {
        val link = call(request("v1/web-login").post("{}".toRequestBody(JSON)).build()) {
            json.parseToJsonElement(it).jsonObject["token"]?.jsonPrimitive?.content
        } ?: throw ApiException(null, "Unexpected answer from the server")
        val open = Request.Builder()
            .url(baseUrl.newBuilder().addPathSegment("web-login").addPathSegment(link).build())
            .build()
        http.newBuilder().followRedirects(false).build().newCall(open).execute().use { response ->
            val cookies = response.headers("Set-Cookie")
            if (response.code !in WEB_LOGIN_OK || cookies.isEmpty()) {
                throw ApiException(response.code, "Web sign-in failed (HTTP ${response.code})")
            }
            cookies
        }
    }

    override suspend fun uploadReport(json: String): Unit = withContext(Dispatchers.IO) {
        call(request("v1/device/reports").post(json.toRequestBody(JSON)).build()) { }
    }

    /** The server's ranked settings search: `GET /v1/settings/index?q=<text>` over the same settings schema. */
    suspend fun settingsIndex(query: String): List<SettingsHit> = withContext(Dispatchers.IO) {
        val url = (baseUrl.resolve("v1/settings/index") ?: throw ApiException(null, "Bad server address"))
            .newBuilder()
            .addQueryParameter("q", query)
            .build()
        val builder = Request.Builder().url(url)
        if (token != null) builder.header("Authorization", "Bearer $token")
        call(builder.build()) { json.decodeFromString<SettingsIndexResponse>(it).results }
    }

    override suspend fun speech(wav: ByteArray, language: String?): Spoken = withContext(Dispatchers.IO) {
        val form = MultipartBody.Builder().setType(MultipartBody.FORM)
            .addFormDataPart("audio", "recording.wav", wav.toRequestBody("audio/wav".toMediaType()))
        if (!language.isNullOrBlank()) form.addFormDataPart("language", language)
        val request = request("v1/speech").post(form.build()).build()
        val client = http.newBuilder().writeTimeout(SPEECH_TIMEOUT_S, TimeUnit.SECONDS).readTimeout(SPEECH_TIMEOUT_S, TimeUnit.SECONDS).build()
        client.newCall(request).execute().use { response ->
            val body = response.body?.string().orEmpty()
            if (!response.isSuccessful) throw ApiException(response.code, speechError(response.code, body))
            val spoken = heard(body)
            val text = spoken.text.trim()
            if (text.isEmpty()) throw ApiException(response.code, NO_SPEECH_MESSAGE)
            spoken.copy(text = text)
        }
    }

    /** The words and the heard language of a `POST /v1/speech` answer; an answer that is not JSON says nothing. */
    private fun heard(body: String): Spoken {
        val parsed = runCatching { json.parseToJsonElement(body).jsonObject }.getOrNull() ?: return Spoken("")
        val text = runCatching { parsed["text"]?.jsonPrimitive?.content }.getOrNull()
        val language = runCatching { parsed["language"]?.jsonPrimitive?.contentOrNull }.getOrNull()
        return Spoken(text ?: "", language?.trim()?.takeIf { it.isNotEmpty() })
    }

    private fun speechError(code: Int, text: String): String {
        if (code == 401) return errorText(code, text)
        val json = runCatching { json.parseToJsonElement(text).jsonObject.errorField() }.getOrNull()
        val plain = json ?: text.trim()
        return plain.lineSequence().firstOrNull().orEmpty().take(200).ifBlank { "Server error (HTTP $code)" }
    }

    private fun request(path: String): Request.Builder {
        val builder = Request.Builder().url(baseUrl.resolve(path) ?: throw ApiException(null, "Bad server address"))
        if (token != null) builder.header("Authorization", "Bearer $token")
        return builder
    }

    private fun <T> call(request: Request, parse: (String) -> T): T {
        http.newCall(request).execute().use { response ->
            val text = response.body?.string().orEmpty()
            if (!response.isSuccessful) throw ApiException(response.code, errorText(response.code, text))
            return try {
                parse(text)
            } catch (e: SerializationException) {
                throw ApiException(response.code, "Unexpected answer from the server")
            }
        }
    }

    private fun errorText(code: Int, text: String): String {
        val message = runCatching { json.parseToJsonElement(text).jsonObject.errorField() }.getOrNull()
        val plain = text.trim().lineSequence().firstOrNull().orEmpty().take(200)
        return when {
            code == 401 -> "Not paired any more. Pair this phone again."
            !message.isNullOrBlank() -> message.lineSequence().first().take(200)
            plain.isNotBlank() -> plain
            else -> "Server error (HTTP $code)"
        }
    }

    private fun JsonObject.errorField(): String? = this["error"]?.jsonPrimitive?.content

    companion object {
        private const val SPEECH_TIMEOUT_S = 60L
        private val WEB_LOGIN_OK = 200..399
        private val JSON = "application/json; charset=utf-8".toMediaType()
        private const val PLAIN_HTTP = "http://"

        fun parseBaseUrl(input: String): HttpUrl? {
            val trimmed = input.trim().trimEnd('/')
            if (trimmed.isEmpty() || trimmed.endsWith(":")) return null
            val withScheme = if (trimmed.contains("://")) trimmed else "https://$trimmed"
            return withScheme.toHttpUrlOrNull()?.takeIf { it.host.isNotEmpty() }?.withTrailingSlash()
        }

        /** An address typed with `http://` parses and then fails late with an obscure error, so the pairing screen says so at once. */
        fun isPlainHttp(input: String): Boolean = input.trim().startsWith(PLAIN_HTTP, ignoreCase = true)

        fun HttpUrl.withTrailingSlash(): HttpUrl =
            if (encodedPath.endsWith("/")) this else newBuilder().addPathSegment("").build()
    }
}
