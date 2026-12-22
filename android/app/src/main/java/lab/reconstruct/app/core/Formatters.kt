package lab.reconstruct.app.core

import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale
import kotlin.math.roundToInt

object Formatters {

    private val stamp = DateTimeFormatter.ofPattern("dd MMM yyyy, HH:mm", Locale.getDefault())

    fun bytes(value: Long?): String {
        if (value == null || value < 0) return "—"
        if (value < 1024) return "$value B"
        val units = listOf("KB", "MB", "GB", "TB")
        var size = value.toDouble() / 1024.0
        var index = 0
        while (size >= 1024 && index < units.lastIndex) {
            size /= 1024.0
            index++
        }
        return if (size >= 100) "${size.roundToInt()} ${units[index]}"
        else String.format(Locale.getDefault(), "%.1f %s", size, units[index])
    }

    fun percent(value: Int?): String = if (value == null) "—" else "$value%"

    fun speed(bytesPerSecond: Double): String =
        if (bytesPerSecond <= 0.0) "—" else "${bytes(bytesPerSecond.toLong())}/s"

    fun eta(secondsRemaining: Long): String {
        if (secondsRemaining <= 0) return "—"
        val minutes = secondsRemaining / 60
        val hours = minutes / 60
        return when {
            hours > 0 -> "${hours}h ${minutes % 60}m"
            minutes > 0 -> "${minutes}m ${secondsRemaining % 60}s"
            else -> "${secondsRemaining}s"
        }
    }

    fun timestamp(iso: String?): String {
        if (iso.isNullOrBlank()) return "—"
        return runCatching {
            val parsed = Instant.parse(iso.replace("Z", "+00:00"))
            stamp.format(parsed.atZone(ZoneId.systemDefault()))
        }.getOrDefault(iso)
    }
}
