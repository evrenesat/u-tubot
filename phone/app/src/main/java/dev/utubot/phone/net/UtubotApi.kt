package dev.utubot.phone.net

import dev.utubot.phone.model.Ask
import dev.utubot.phone.model.AskCreated
import dev.utubot.phone.model.AskList
import dev.utubot.phone.model.AskRequest
import dev.utubot.phone.model.EnrollResponse
import dev.utubot.phone.model.PairRequest
import dev.utubot.phone.model.PairResponse
import dev.utubot.phone.model.ScreenView
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.SerializationException
import kotlinx.serialization.decodeFromString
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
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

    override suspend fun screen(waitMs: Int?, have: Int?): ScreenView = withContext(Dispatchers.IO) {
        val query = buildList {
            if (waitMs != null) add("wait_ms=$waitMs")
            if (have != null) add("have=$have")
        }
        val path = if (query.isEmpty()) "v1/me/screen" else "v1/me/screen?${query.joinToString("&")}"
        val timeoutHttp = http.newBuilder()
            .readTimeout(((waitMs ?: 0) / 1000L + 15L), TimeUnit.SECONDS)
            .build()
        call(request(path).build(), timeoutHttp) { json.decodeFromString<ScreenView>(it) }
    }

    override suspend fun frame(): ByteArray? = withContext(Dispatchers.IO) {
        bytes(request("v1/me/screen/frame").build())
    }

    override suspend fun ask(question: String): AskCreated = withContext(Dispatchers.IO) {
        val body = json.encodeToString(AskRequest(question)).toRequestBody(JSON)
        call(request("v1/me/screen/ask").post(body).build()) { json.decodeFromString(it) }
    }

    override suspend fun asks(): List<Ask> = withContext(Dispatchers.IO) {
        call(request("v1/me/screen/asks").build()) { json.decodeFromString<AskList>(it).asks }
    }

    override suspend fun frameUrl(path: String): ByteArray? = withContext(Dispatchers.IO) {
        bytes(request(path.removePrefix("/")).build())
    }

    /** `POST /v1/device/reports` with a JSON report (a paired device only). */
    override suspend fun uploadReport(json: String): Unit = withContext(Dispatchers.IO) {
        call(request("v1/device/reports").post(json.toRequestBody(JSON)).build()) { }
    }

    /** `POST /v1/me/voice-log` with the phone's voice log as plain text (a paired phone only). */
    override suspend fun uploadVoiceLog(text: String, appVersion: String): Unit = withContext(Dispatchers.IO) {
        val request = request("v1/me/voice-log")
            .header(VOICE_LOG_VERSION_HEADER, appVersion.take(VOICE_LOG_VERSION_CHARS))
            .post(text.toRequestBody(PLAIN))
            .build()
        call(request) { }
    }

    override suspend fun speech(wav: ByteArray, language: String?): String = withContext(Dispatchers.IO) {
        val form = MultipartBody.Builder().setType(MultipartBody.FORM)
            .addFormDataPart("audio", "recording.wav", wav.toRequestBody("audio/wav".toMediaType()))
        if (!language.isNullOrBlank()) form.addFormDataPart("language", language)
        val request = request("v1/speech").post(form.build()).build()
        val client = http.newBuilder().writeTimeout(SPEECH_TIMEOUT_S, TimeUnit.SECONDS).readTimeout(SPEECH_TIMEOUT_S, TimeUnit.SECONDS).build()
        client.newCall(request).execute().use { response ->
            val text = response.body?.string().orEmpty()
            if (!response.isSuccessful) throw ApiException(response.code, speechError(response.code, text))
            val spoken = try {
                json.parseToJsonElement(text).jsonObject["text"]?.jsonPrimitive?.content
            } catch (e: Exception) {
                null
            }
            spoken?.trim().takeUnless { it.isNullOrEmpty() } ?: throw ApiException(response.code, NO_SPEECH_MESSAGE)
        }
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

    private fun <T> call(request: Request, client: OkHttpClient = http, parse: (String) -> T): T {
        client.newCall(request).execute().use { response ->
            val text = response.body?.string().orEmpty()
            if (!response.isSuccessful) throw ApiException(response.code, errorText(response.code, text))
            return try {
                parse(text)
            } catch (e: SerializationException) {
                throw ApiException(response.code, "Unexpected answer from the server")
            }
        }
    }

    private fun bytes(request: Request): ByteArray? {
        http.newCall(request).execute().use { response ->
            if (response.code == 404 || response.code == 204) return null
            if (!response.isSuccessful) {
                throw ApiException(response.code, errorText(response.code, response.body?.string().orEmpty()))
            }
            return response.body?.bytes()?.takeIf { it.isNotEmpty() }
        }
    }

    private fun errorText(code: Int, text: String): String {
        val message = runCatching { json.parseToJsonElement(text).jsonObject.errorField() }.getOrNull()
        return when {
            code == 401 -> "Not paired any more. Pair this phone again."
            !message.isNullOrBlank() -> message.lineSequence().first().take(200)
            else -> "Server error (HTTP $code)"
        }
    }

    private fun JsonObject.errorField(): String? = this["error"]?.jsonPrimitive?.content

    companion object {
        private const val SPEECH_TIMEOUT_S = 60L
        private val WEB_LOGIN_OK = 200..399
        private val JSON = "application/json; charset=utf-8".toMediaType()
        private val PLAIN = "text/plain; charset=utf-8".toMediaType()
        private const val VOICE_LOG_VERSION_HEADER = "x-utubot-app-version"
        private const val VOICE_LOG_VERSION_CHARS = 120

        fun parseBaseUrl(input: String): HttpUrl? {
            val trimmed = input.trim().trimEnd('/')
            if (trimmed.isEmpty() || trimmed.endsWith(":")) return null
            val withScheme = if (trimmed.contains("://")) trimmed else "https://$trimmed"
            return withScheme.toHttpUrlOrNull()?.takeIf { it.host.isNotEmpty() }?.withTrailingSlash()
        }

        fun HttpUrl.withTrailingSlash(): HttpUrl =
            if (encodedPath.endsWith("/")) this else newBuilder().addPathSegment("").build()
    }
}
