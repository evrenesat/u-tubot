package dev.utubot.phone.voice

import ai.picovoice.porcupine.Porcupine
import android.content.Context
import dev.utubot.phone.R
import java.io.File

/** Porcupine with R2T4's custom "R2T4" keyword file. */
class WakeWordDetector private constructor(private val porcupine: Porcupine) : WakeDetector {
    override fun detect(frame: ShortArray): Boolean {
        if (frame.size != porcupine.frameLength) return false
        return porcupine.process(frame) >= 0
    }

    fun release() = porcupine.delete()

    companion object {
        /** Throws with a readable message when the key or keyword file is rejected. */
        fun create(context: Context, accessKey: String): WakeWordDetector {
            val keyword = File(context.filesDir, "r_two_t_four.ppn")
            context.resources.openRawResource(R.raw.r_two_t_four).use { input ->
                keyword.outputStream().use { input.copyTo(it) }
            }
            val porcupine = Porcupine.Builder()
                .setAccessKey(accessKey)
                .setKeywordPath(keyword.absolutePath)
                .build(context)
            return WakeWordDetector(porcupine)
        }
    }
}
