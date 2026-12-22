package lab.reconstruct.app.data.repo

import kotlinx.coroutines.flow.Flow
import lab.reconstruct.app.data.api.ApiClient
import lab.reconstruct.app.data.api.JobDto
import lab.reconstruct.app.data.api.LogDto
import lab.reconstruct.app.data.api.SummaryDto
import lab.reconstruct.app.data.api.TreeEntryDto
import lab.reconstruct.app.data.local.JobDao
import lab.reconstruct.app.data.local.JobEntity

class JobRepository(
    private val apiClient: ApiClient,
    private val jobDao: JobDao,
) {

    val cached: Flow<List<JobEntity>> = jobDao.observeAll()

    suspend fun refreshList(): List<JobDto> {
        val jobs = apiClient.api().listJobs()
        jobDao.upsertAll(
            jobs.map {
                JobEntity(
                    id = it.id,
                    packageName = it.packageName,
                    versionName = it.versionName,
                    status = it.status,
                    stage = it.stage,
                    progress = it.progress,
                    rebuildStatus = it.rebuildStatus,
                    zipSize = it.outputZipSize,
                    zipSha256 = it.outputZipSha256,
                    updatedAt = System.currentTimeMillis(),
                )
            }
        )
        return jobs
    }

    suspend fun job(id: String): JobDto = apiClient.api().getJob(id)

    suspend fun status(id: String) = apiClient.api().jobStatus(id)

    suspend fun logs(id: String, afterSeq: Int): List<LogDto> = apiClient.api().jobLogs(id, afterSeq)

    suspend fun summary(id: String): SummaryDto = apiClient.api().jobSummary(id)

    suspend fun tree(id: String, path: String): List<TreeEntryDto> = apiClient.api().jobTree(id, path)

    suspend fun retry(id: String): JobDto = apiClient.api().retryJob(id)

    suspend fun delete(id: String) {
        apiClient.api().deleteJob(id)
        jobDao.delete(id)
    }
}
