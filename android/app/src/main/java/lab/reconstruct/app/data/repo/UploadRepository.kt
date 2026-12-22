package lab.reconstruct.app.data.repo

import android.content.Context
import android.net.Uri
import androidx.work.BackoffPolicy
import androidx.work.Constraints
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkInfo
import androidx.work.WorkManager
import androidx.work.workDataOf
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.map
import lab.reconstruct.app.core.LocalFileInfo
import lab.reconstruct.app.core.SettingsStore
import lab.reconstruct.app.data.api.ApiClient
import lab.reconstruct.app.data.api.UploadCreateRequest
import lab.reconstruct.app.data.api.UploadDto
import lab.reconstruct.app.data.local.UploadDao
import lab.reconstruct.app.data.local.UploadEntity
import lab.reconstruct.app.work.UploadWorker
import java.util.concurrent.TimeUnit

class UploadRepository(
    private val context: Context,
    private val apiClient: ApiClient,
    private val settings: SettingsStore,
    private val uploadDao: UploadDao,
) {

    val uploads: Flow<List<UploadEntity>> = uploadDao.observeAll()

    fun observe(id: String): Flow<UploadEntity?> = uploadDao.observe(id)

    suspend fun find(id: String): UploadEntity? = uploadDao.find(id)

    /** Used by the transfer worker to keep the local row in step with the server. */
    suspend fun save(entity: UploadEntity) = uploadDao.upsert(entity)

    /** Registers the upload on the server, then queues the transfer. */
    suspend fun createAndStart(file: LocalFileInfo): UploadDto {
        val chunkSize = settings.current().chunkSizeBytes
        val created = apiClient.api().createUpload(
            UploadCreateRequest(
                filename = file.displayName,
                size = file.sizeBytes,
                mimeType = file.mimeType,
                sha256 = file.sha256,
                chunkSize = chunkSize,
            )
        )
        uploadDao.upsert(
            UploadEntity(
                id = created.id,
                filename = created.filename,
                size = created.size,
                chunkSize = created.chunkSize,
                totalParts = created.totalParts,
                receivedParts = created.receivedParts,
                receivedBytes = created.receivedBytes,
                status = created.status,
                localUri = file.uri.toString(),
                sha256 = file.sha256,
                createdAt = System.currentTimeMillis(),
                lastActivityAt = System.currentTimeMillis(),
            )
        )
        enqueue(created.id, file.uri, file.sha256, created.chunkSize)
        return created
    }

    /** Re-queues an upload that was interrupted (app closed, network lost, paused). */
    suspend fun resume(uploadId: String) {
        val entity = uploadDao.find(uploadId) ?: return
        enqueue(uploadId, Uri.parse(entity.localUri), entity.sha256, entity.chunkSize)
    }

    fun pause(uploadId: String) {
        WorkManager.getInstance(context).cancelUniqueWork(workName(uploadId))
    }

    fun workInfo(uploadId: String): Flow<WorkInfo?> =
        WorkManager.getInstance(context).getWorkInfosForUniqueWorkFlow(workName(uploadId))
            .map { it.firstOrNull() }

    suspend fun refreshFromServer(uploadId: String) {
        val remote = apiClient.api().getUpload(uploadId)
        val existing = uploadDao.find(uploadId) ?: return
        uploadDao.upsert(
            existing.copy(
                receivedParts = remote.receivedParts,
                receivedBytes = remote.receivedBytes,
                totalParts = remote.totalParts,
                status = remote.status,
                lastActivityAt = System.currentTimeMillis(),
            )
        )
    }

    suspend fun delete(uploadId: String) {
        runCatching { apiClient.api().deleteUpload(uploadId) }
        uploadDao.delete(uploadId)
    }

    private fun enqueue(uploadId: String, uri: Uri, sha256: String?, chunkSize: Int) {
        val wifiOnly = runCatching { settings.current().wifiOnly }.getOrDefault(true)
        val request = OneTimeWorkRequestBuilder<UploadWorker>()
            .setInputData(
                workDataOf(
                    UploadWorker.KEY_UPLOAD_ID to uploadId,
                    UploadWorker.KEY_URI to uri.toString(),
                    UploadWorker.KEY_SHA256 to sha256,
                    UploadWorker.KEY_CHUNK_SIZE to chunkSize,
                )
            )
            .setConstraints(
                Constraints.Builder()
                    .setRequiredNetworkType(if (wifiOnly) NetworkType.UNMETERED else NetworkType.CONNECTED)
                    .build()
            )
            .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 30, TimeUnit.SECONDS)
            .addTag(UploadWorker.TAG)
            .build()
        WorkManager.getInstance(context)
            .enqueueUniqueWork(workName(uploadId), ExistingWorkPolicy.KEEP, request)
    }

    private fun workName(uploadId: String) = "upload-$uploadId"
}
