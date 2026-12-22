package lab.reconstruct.app.data.repo

import android.content.Context
import android.net.Uri
import androidx.work.BackoffPolicy
import androidx.work.Constraints
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.workDataOf
import kotlinx.coroutines.flow.Flow
import lab.reconstruct.app.data.local.DownloadDao
import lab.reconstruct.app.data.local.DownloadEntity
import lab.reconstruct.app.work.DownloadWorker
import java.util.concurrent.TimeUnit

class DownloadRepository(
    private val context: Context,
    private val downloadDao: DownloadDao,
) {

    fun observe(jobId: String): Flow<DownloadEntity?> = downloadDao.observe(jobId)

    suspend fun start(jobId: String, destination: Uri, fileName: String, totalBytes: Long, sha256: String?) {
        downloadDao.upsert(
            DownloadEntity(
                jobId = jobId,
                destinationUri = destination.toString(),
                fileName = fileName,
                downloadedBytes = 0,
                totalBytes = totalBytes,
                sha256 = sha256,
                verified = false,
                status = "QUEUED",
                updatedAt = System.currentTimeMillis(),
            )
        )
        val request = OneTimeWorkRequestBuilder<DownloadWorker>()
            .setInputData(
                workDataOf(
                    DownloadWorker.KEY_JOB_ID to jobId,
                    DownloadWorker.KEY_URI to destination.toString(),
                    DownloadWorker.KEY_SHA256 to sha256,
                    DownloadWorker.KEY_TOTAL to totalBytes,
                )
            )
            .setConstraints(
                Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build()
            )
            .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 30, TimeUnit.SECONDS)
            .addTag(DownloadWorker.TAG)
            .build()
        WorkManager.getInstance(context)
            .enqueueUniqueWork("download-$jobId", ExistingWorkPolicy.KEEP, request)
    }

    fun cancel(jobId: String) {
        WorkManager.getInstance(context).cancelUniqueWork("download-$jobId")
    }

    suspend fun find(jobId: String): DownloadEntity? = downloadDao.find(jobId)

    /** Called by [lab.reconstruct.app.work.DownloadWorker] after every progress step. */
    suspend fun saveProgress(entity: DownloadEntity) = downloadDao.upsert(entity)
}
