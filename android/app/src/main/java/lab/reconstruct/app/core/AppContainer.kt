package lab.reconstruct.app.core

import android.content.Context
import lab.reconstruct.app.data.api.ApiClient
import lab.reconstruct.app.data.auth.AuthRepository
import lab.reconstruct.app.data.auth.TokenVault
import lab.reconstruct.app.data.local.LabDatabase
import lab.reconstruct.app.data.repo.DownloadRepository
import lab.reconstruct.app.data.repo.JobRepository
import lab.reconstruct.app.data.repo.UploadRepository

/** Hand-rolled dependency graph: one instance per process, no reflection. */
class AppContainer(private val context: Context) {

    val settings = SettingsStore(context)
    val vault = TokenVault(context)
    val apiClient = ApiClient(context, settings, vault)
    val auth = AuthRepository(apiClient, vault)

    private val database = LabDatabase.build(context)

    val uploads = UploadRepository(context, apiClient, settings, database.uploadDao())
    val jobs = JobRepository(apiClient, database.jobDao())
    val downloads = DownloadRepository(context, database.downloadDao())

    val appContext: Context get() = context.applicationContext
}
