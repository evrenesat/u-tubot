package dev.utubot.phone.audio

import java.nio.ByteBuffer
import java.nio.ByteOrder

const val SAMPLE_RATE = 16_000
const val CHANNELS = 1
const val BITS_PER_SAMPLE = 16
const val WAV_HEADER_BYTES = 44
private const val PCM_FORMAT = 1
private const val FMT_CHUNK_BYTES = 16

fun wavOf(pcm: ByteArray, sampleRate: Int = SAMPLE_RATE): ByteArray {
    val blockAlign = CHANNELS * BITS_PER_SAMPLE / 8
    val buffer = ByteBuffer.allocate(WAV_HEADER_BYTES + pcm.size).order(ByteOrder.LITTLE_ENDIAN)
    buffer.put("RIFF".toByteArray()).putInt(WAV_HEADER_BYTES - 8 + pcm.size).put("WAVE".toByteArray())
    buffer.put("fmt ".toByteArray()).putInt(FMT_CHUNK_BYTES).putShort(PCM_FORMAT.toShort())
    buffer.putShort(CHANNELS.toShort()).putInt(sampleRate).putInt(sampleRate * blockAlign)
    buffer.putShort(blockAlign.toShort()).putShort(BITS_PER_SAMPLE.toShort())
    buffer.put("data".toByteArray()).putInt(pcm.size).put(pcm)
    return buffer.array()
}
