package dev.utubot.phone.qr

import com.google.zxing.BarcodeFormat
import com.google.zxing.BinaryBitmap
import com.google.zxing.DecodeHintType
import com.google.zxing.MultiFormatReader
import com.google.zxing.NotFoundException
import com.google.zxing.RGBLuminanceSource
import com.google.zxing.common.HybridBinarizer

fun decodeQr(width: Int, height: Int, argb: IntArray): String? {
    val reader = MultiFormatReader()
    reader.setHints(
        mapOf(
            DecodeHintType.POSSIBLE_FORMATS to listOf(BarcodeFormat.QR_CODE),
            DecodeHintType.TRY_HARDER to true,
        ),
    )
    return try {
        reader.decode(BinaryBitmap(HybridBinarizer(RGBLuminanceSource(width, height, argb)))).text
    } catch (e: NotFoundException) {
        null
    } finally {
        reader.reset()
    }
}
