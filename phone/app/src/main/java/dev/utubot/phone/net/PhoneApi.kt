package dev.utubot.phone.net

import dev.utubot.phone.model.Ask
import dev.utubot.phone.model.AskCreated
import dev.utubot.phone.model.ScreenState

interface PhoneApi {
    suspend fun screen(waitMs: Int? = null): ScreenState
    suspend fun frame(): ByteArray?
    suspend fun ask(question: String): AskCreated
    suspend fun asks(): List<Ask>
    suspend fun askFrame(id: String): ByteArray?
}
