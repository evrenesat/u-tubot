package dev.utubot.phone.net

interface PhoneApi {
    suspend fun uploadReport(json: String): Unit = throw UnsupportedOperationException()
    suspend fun speech(wav: ByteArray, language: String?): String = throw UnsupportedOperationException()
}