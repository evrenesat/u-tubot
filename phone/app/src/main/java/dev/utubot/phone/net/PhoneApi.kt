package dev.utubot.phone.net

import dev.utubot.phone.model.Ask
import dev.utubot.phone.model.AskCreated
import dev.utubot.phone.model.ScreenView

interface PhoneApi {
    suspend fun screen(waitMs: Int? = null, have: Int? = null): ScreenView
    suspend fun frame(): ByteArray?
    suspend fun ask(question: String): AskCreated
    suspend fun asks(): List<Ask>
    suspend fun frameUrl(path: String): ByteArray?
    suspend fun uploadReport(json: String): Unit = throw UnsupportedOperationException()
    suspend fun uploadVoiceLog(text: String, appVersion: String): Unit = throw UnsupportedOperationException()
    suspend fun speech(wav: ByteArray, language: String?): String = throw UnsupportedOperationException()
}
