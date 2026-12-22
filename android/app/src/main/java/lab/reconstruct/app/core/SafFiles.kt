package lab.reconstruct.app.core

import android.content.ContentResolver
import android.content.Context
import android.net.Uri
import android.provider.OpenableColumns
import java.security.MessageDigest

/** Everything the app needs to know about a file the user picked with SAF. */
data class LocalFileInfo(
    val uri: Uri,
    val displayName: String,
    val sizeBytes: Long,
    val lastModified: Long?,
    val mimeType: String,
    val sha256: String?,
    val packageName: String?,
    val versionName: String?,
    val versionCode: Long?,
)

object SafFiles {

    private const val BUFFER = 1 shl 20

    fun query(context: Context, uri: Uri): LocalFileInfo {
        val resolver = context.contentResolver
        var name = uri.lastPathSegment ?: "selected.apk"
        var size = -1L
        var modified: Long? = null
        resolver.query(uri, null, null, null, null)?.use { cursor ->
            if (cursor.moveToFirst()) {
                cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME).takeIf { it >= 0 }?.let {
                    name = cursor.getString(it) ?: name
                }
                cursor.getColumnIndex(OpenableColumns.SIZE).takeIf { it >= 0 }?.let {
                    if (!cursor.isNull(it)) size = cursor.getLong(it)
                }
                cursor.getColumnIndex("last_modified").takeIf { it >= 0 }?.let {
                    if (!cursor.isNull(it)) modified = cursor.getLong(it)
                }
            }
        }
        val mime = resolver.getType(uri) ?: "application/vnd.android.package-archive"
        return LocalFileInfo(
            uri = uri,
            displayName = name,
            sizeBytes = if (size > 0) size else streamSize(resolver, uri),
            lastModified = modified,
            mimeType = mime,
            sha256 = null,
            packageName = null,
            versionName = null,
            versionCode = null,
        )
    }

    private fun streamSize(resolver: ContentResolver, uri: Uri): Long =
        runCatching {
            resolver.openAssetFileDescriptor(uri, "r")?.use { it.length }
        }.getOrNull()?.takeIf { it > 0 } ?: 0L

    /**
     * Reads the package identity straight out of the APK header.
     *
     * [android.content.pm.PackageManager.getPackageArchiveInfo] needs a real file
     * path, and a SAF document URI is not one. When the picker handed us a
     * filesystem path we report the values; otherwise we return nulls and the UI
     * says "not readable locally" instead of guessing.
     */
    fun readPackageInfo(context: Context, uri: Uri): Triple<String?, String?, Long?> {
        val path = when (uri.scheme) {
            "file" -> uri.path
            null -> uri.path
            else -> null
        } ?: return Triple(null, null, null)
        return runCatching {
            val flags = android.content.pm.PackageManager.GET_ACTIVITIES
            val info = context.packageManager.getPackageArchiveInfo(path, flags)
            Triple(info?.packageName, info?.versionName, info?.let { it.longVersionCode })
        }.getOrDefault(Triple(null, null, null))
    }

    /**
     * Streams the whole file to compute SHA-256. This is the only pass over the
     * bytes on the device: the upload worker reads again per chunk and never keeps
     * a second copy.
     */
    fun sha256(context: Context, uri: Uri): String? = runCatching {
        val digest = MessageDigest.getInstance("SHA-256")
        context.contentResolver.openInputStream(uri)?.use { input ->
            val buffer = ByteArray(BUFFER)
            while (true) {
                val read = input.read(buffer)
                if (read <= 0) break
                digest.update(buffer, 0, read)
            }
        } ?: return null
        digest.digest().joinToString("") { "%02x".format(it) }
    }.getOrNull()
}
