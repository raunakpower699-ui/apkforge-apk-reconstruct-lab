package lab.reconstruct.app.work

import android.content.Context
import android.net.Uri
import android.os.SystemClock
import androidx.work.CoroutineWorker
import androidx.work.ForegroundInfo
import androidx.work.WorkerParameters
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import lab.reconstruct.app.LabApplication
import lab.reconstruct.app.core.Formatters
import lab.reconstruct.app.data.api.ApiException
import lab.reconstruct.app.data.api.CompleteRequest
import lab.reconstruct.app.data.local.UploadEntity
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.FileInputStream
import java.security.MessageDigest
import kotlin.math.min

/**
 * Chunked, resumable upload.
 *
 * The worker asks the server which parts it already has, then sends only the
 * missing ones. A chunk is read straight out of the picked document with a
 * bounded read, hashed, and posted; nothing larger than one chunk is ever held in
 * memory, so a 10 GB APK costs one chunk of RAM.
 */
class UploadWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {

    override suspend fun doWork(): Result = withContext(Dispatchers.IO) {
        val uploadId = inputData.getString(KEY_UPLOAD_ID) ?: return@withContext Result.failure()
        val container = (applicationContext as LabApplication).container
        val dao = container.uploads
        val api = container.apiClient.api()

        setForeground(foreground(uploadId, "Preparing upload", 0, true))

        val remote = try {
            api.getUpload(uploadId)
        } catch (e: ApiException) {
            return@withContext if (e.httpStatus in 400..499) Result.failure() else Result.retry()
        } catch (e: Exception) {
            return@withContext Result.retry()
        }

        val uri = Uri.parse(inputData.getString(KEY_URI) ?: return@withContext Result.failure())
        val chunk = remote.chunkSize
        val total = remote.totalParts
        val declaredSha = inputData.getString(KEY_SHA256)
        val received = remote.receivedPartNumbers.toMutableSet()
        var uploadedBytes = remote.receivedBytes
        val startedAt = SystemClock.elapsedRealtime()
        val baseline = uploadedBytes

        for (part in 1..total) {
            if (isStopped) return@withContext Result.retry()
            if (part in received) continue

            val offset = (part - 1).toLong() * chunk
            val length = min(chunk.toLong(), remote.size - offset).toInt()
            if (length <= 0) return@withContext Result.failure()

            val bytes = readRange(uri, offset, length) ?: return@withContext Result.retry()
            val digest = sha256(bytes)

            val ack = try {
                api.uploadPart(
                    id = uploadId,
                    partNumber = part.toString().toRequestBody(PLAIN),
                    sha256 = digest.toRequestBody(PLAIN),
                    data = MultipartBody.Part.createFormData(
                        "data", "part-$part", bytes.toRequestBody(BINARY)
                    ),
                )
            } catch (e: ApiException) {
                return@withContext when {
                    e.code == "UPLOAD_PART_CHECKSUM_MISMATCH" -> Result.failure()
                    e.httpStatus in 500..599 -> Result.retry()
                    else -> Result.retry()
                }
            } catch (e: Exception) {
                return@withContext Result.retry()
            }

            uploadedBytes = ack.receivedBytes
            received.add(part)
            val percent = ((uploadedBytes * 100) / maxOf(1L, remote.size)).toInt()
            val elapsedSeconds = maxOf(1L, (SystemClock.elapsedRealtime() - startedAt) / 1000)
            val speed = (uploadedBytes - baseline).toDouble() / elapsedSeconds
            val remaining = if (speed > 1.0) ((remote.size - uploadedBytes) / speed).toLong() else 0L
            dao.save(
                UploadEntity(
                    id = uploadId,
                    filename = remote.filename,
                    size = remote.size,
                    chunkSize = chunk,
                    totalParts = total,
                    receivedParts = received.size,
                    receivedBytes = uploadedBytes,
                    status = "UPLOADING",
                    localUri = uri.toString(),
                    sha256 = declaredSha,
                    createdAt = System.currentTimeMillis(),
                    lastActivityAt = System.currentTimeMillis(),
                )
            )
            setForeground(
                foreground(
                    uploadId,
                    "${Formatters.bytes(uploadedBytes)} / ${Formatters.bytes(remote.size)} · " +
                        "${Formatters.speed(speed)} · ${Formatters.eta(remaining)} left",
                    percent,
                    false,
                )
            )
        }

        try {
            api.completeUpload(uploadId, CompleteRequest(declaredSha, createJob = true))
        } catch (e: ApiException) {
            dao.find(uploadId)?.let { dao.save(it.copy(status = "FAILED")) }
            return@withContext Result.failure()
        } catch (e: Exception) {
            return@withContext Result.retry()
        }

        dao.find(uploadId)?.let { dao.save(it.copy(status = "COMPLETED", receivedParts = total)) }
        Notifications.finished(
            applicationContext,
            notificationId(uploadId),
            "Upload complete",
            "${remote.filename} was uploaded and queued for processing.",
        )
        Result.success()
    }

    private fun readRange(uri: Uri, offset: Long, length: Int): ByteArray? {
        return runCatching {
            applicationContext.contentResolver.openFileDescriptor(uri, "r")?.use { pfd ->
                FileInputStream(pfd.fileDescriptor).use { input ->
                    var skipped = 0L
                    while (skipped < offset) {
                        val step = input.skip(offset - skipped)
                        if (step <= 0) break
                        skipped += step
                    }
                    val buffer = ByteArray(length)
                    var filled = 0
                    while (filled < length) {
                        val read = input.read(buffer, filled, length - filled)
                        if (read <= 0) break
                        filled += read
                    }
                    if (filled == 0) null else buffer.copyOf(filled)
                }
            }
        }.getOrNull()
    }

    private fun sha256(bytes: ByteArray): String {
        val digest = MessageDigest.getInstance("SHA-256").digest(bytes)
        return digest.joinToString("") { "%02x".format(it) }
    }

    private fun foreground(uploadId: String, detail: String, percent: Int, indeterminate: Boolean): ForegroundInfo =
        ForegroundInfo(
            notificationId(uploadId),
            Notifications.progress(
                applicationContext,
                notificationId(uploadId),
                "Uploading APK",
                detail,
                percent,
                indeterminate,
            ),
            foregroundServiceType(),
        )

    /** The typed foreground service flag only exists from Android 10. */
    private fun foregroundServiceType(): Int =
        if (android.os.Build.VERSION.SDK_INT >= android.os.Build.VERSION_CODES.Q) {
            android.content.pm.ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC
        } else {
            0
        }

    private fun notificationId(uploadId: String): Int = 1000 + (uploadId.hashCode() and 0x0FFF)

    companion object {
        const val TAG = "arxlab-upload"
        const val KEY_UPLOAD_ID = "upload_id"
        const val KEY_URI = "uri"
        const val KEY_SHA256 = "sha256"
        const val KEY_CHUNK_SIZE = "chunk_size"
        private val PLAIN = "text/plain".toMediaType()
        private val BINARY = "application/octet-stream".toMediaType()
    }
}
