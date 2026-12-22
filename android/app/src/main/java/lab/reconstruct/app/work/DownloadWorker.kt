package lab.reconstruct.app.work

import android.content.Context
import android.net.Uri
import androidx.work.CoroutineWorker
import androidx.work.ForegroundInfo
import androidx.work.WorkerParameters
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import lab.reconstruct.app.LabApplication
import lab.reconstruct.app.core.Formatters
import lab.reconstruct.app.data.local.DownloadEntity
import java.io.FileOutputStream
import java.security.MessageDigest

/**
 * Resumable ZIP download.
 *
 * Bytes already on disk are measured, then the transfer continues with an HTTP
 * Range request. On completion the file is re-read once to verify its SHA-256
 * against the checksum the server published; a mismatch is reported, never
 * silently accepted.
 */
class DownloadWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {

    override suspend fun doWork(): Result = withContext(Dispatchers.IO) {
        val jobId = inputData.getString(KEY_JOB_ID) ?: return@withContext Result.failure()
        val destination = Uri.parse(inputData.getString(KEY_URI) ?: return@withContext Result.failure())
        val expectedSha = inputData.getString(KEY_SHA256)
        val total = inputData.getLong(KEY_TOTAL, 0L)
        val container = (applicationContext as LabApplication).container
        val api = container.apiClient.api()
        val repo = container.downloads

        val existing = repo.find(jobId)
        var alreadyOnDisk = existing?.downloadedBytes ?: 0L
        alreadyOnDisk = fileSize(destination).coerceAtLeast(0L)
        if (total > 0 && alreadyOnDisk > total) alreadyOnDisk = 0L

        setForeground(foreground(jobId, "Starting download", if (total > 0) ((alreadyOnDisk * 100) / total).toInt() else 0))

        if (total > 0 && alreadyOnDisk == total) {
            return@withContext verifyAndFinish(jobId, destination, expectedSha, total)
        }

        val range = if (alreadyOnDisk > 0) "bytes=$alreadyOnDisk-" else null
        val response = try {
            api.download(jobId, range)
        } catch (e: Exception) {
            return@withContext Result.retry()
        }
        if (!response.isSuccessful) {
            val error = container.apiClient.errorFrom(response)
            return@withContext when {
                error.httpStatus == 416 -> verifyAndFinish(jobId, destination, expectedSha, total)
                error.httpStatus in 500..599 -> Result.retry()
                else -> Result.failure()
            }
        }
        val body = response.body() ?: return@withContext Result.retry()
        val append = alreadyOnDisk > 0 && response.code() == 206

        var written = if (append) alreadyOnDisk else 0L
        val pfd = applicationContext.contentResolver.openFileDescriptor(destination, if (append) "rwa" else "rwt")
            ?: return@withContext Result.failure()
        pfd.use { descriptor ->
            FileOutputStream(descriptor.fileDescriptor).use { out ->
                if (append) {
                    out.channel.position(alreadyOnDisk)
                }
                body.byteStream().use { input ->
                    val buffer = ByteArray(1 shl 20)
                    var lastReport = 0L
                    while (true) {
                        if (isStopped) {
                            persist(repo, jobId, destination, written, total, expectedSha, "PAUSED", false)
                            return@withContext Result.retry()
                        }
                        val read = input.read(buffer)
                        if (read <= 0) break
                        out.write(buffer, 0, read)
                        written += read
                        if (written - lastReport > (4 shl 20) || written == total) {
                            lastReport = written
                            persist(repo, jobId, destination, written, total, expectedSha, "DOWNLOADING", false)
                            val percent = if (total > 0) ((written * 100) / total).toInt() else 0
                            setForeground(
                                foreground(
                                    jobId,
                                    "${Formatters.bytes(written)} / ${Formatters.bytes(total)}",
                                    percent,
                                )
                            )
                        }
                    }
                    out.flush()
                    out.fd.sync()
                }
            }
        }
        if (total > 0 && written < total) {
            persist(repo, jobId, destination, written, total, expectedSha, "PAUSED", false)
            return@withContext Result.retry()
        }
        verifyAndFinish(jobId, destination, expectedSha, written)
    }

    private suspend fun verifyAndFinish(
        jobId: String,
        destination: Uri,
        expectedSha: String?,
        total: Long,
    ): Result {
        val repo = (applicationContext as LabApplication).container.downloads
        val actual = sha256(destination)
        val verified = expectedSha == null || expectedSha.equals(actual, ignoreCase = true)
        persist(
            repo, jobId, destination, total, total, expectedSha,
            if (verified) "VERIFIED" else "CHECKSUM_FAILED", verified,
        )
        Notifications.finished(
            applicationContext,
            notificationId(jobId),
            if (verified) "Download verified" else "Checksum failed",
            if (verified) "The reconstructed ZIP matches the published SHA-256."
            else "The downloaded file does not match the expected SHA-256.",
        )
        return if (verified) Result.success() else Result.failure()
    }

    private suspend fun persist(
        repo: lab.reconstruct.app.data.repo.DownloadRepository,
        jobId: String,
        destination: Uri,
        written: Long,
        total: Long,
        sha256: String?,
        status: String,
        verified: Boolean,
    ) {
        repo.saveProgress(
            DownloadEntity(
                jobId = jobId,
                destinationUri = destination.toString(),
                fileName = destination.lastPathSegment ?: "reconstructed.zip",
                downloadedBytes = written,
                totalBytes = total,
                sha256 = sha256,
                verified = verified,
                status = status,
                updatedAt = System.currentTimeMillis(),
            )
        )
    }

    private fun fileSize(uri: Uri): Long =
        runCatching {
            applicationContext.contentResolver.openFileDescriptor(uri, "r")?.use { it.statSize }
        }.getOrNull() ?: 0L

    private fun sha256(uri: Uri): String? = runCatching {
        val digest = MessageDigest.getInstance("SHA-256")
        applicationContext.contentResolver.openInputStream(uri)?.use { input ->
            val buffer = ByteArray(1 shl 20)
            while (true) {
                val read = input.read(buffer)
                if (read <= 0) break
                digest.update(buffer, 0, read)
            }
        } ?: return null
        digest.digest().joinToString("") { "%02x".format(it) }
    }.getOrNull()

    private fun foreground(jobId: String, detail: String, percent: Int): ForegroundInfo =
        ForegroundInfo(
            notificationId(jobId),
            Notifications.progress(
                applicationContext,
                notificationId(jobId),
                "Downloading reconstructed ZIP",
                detail,
                percent,
                percent == 0,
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

    private fun notificationId(jobId: String): Int = 2000 + (jobId.hashCode() and 0x0FFF)

    companion object {
        const val TAG = "arxlab-download"
        const val KEY_JOB_ID = "job_id"
        const val KEY_URI = "uri"
        const val KEY_SHA256 = "sha256"
        const val KEY_TOTAL = "total"
    }
}
