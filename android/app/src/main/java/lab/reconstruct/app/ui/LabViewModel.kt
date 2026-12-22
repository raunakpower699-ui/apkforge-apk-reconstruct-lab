package lab.reconstruct.app.ui

import android.app.Application
import android.net.Uri
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import lab.reconstruct.app.LabApplication
import lab.reconstruct.app.core.Formatters
import lab.reconstruct.app.core.LocalFileInfo
import lab.reconstruct.app.core.LabSettings
import lab.reconstruct.app.core.SafFiles
import lab.reconstruct.app.data.api.ApiException
import lab.reconstruct.app.data.api.JobDto
import lab.reconstruct.app.data.api.LogDto
import lab.reconstruct.app.data.api.SummaryDto
import lab.reconstruct.app.data.api.SystemStatusDto
import lab.reconstruct.app.data.api.TreeEntryDto
import lab.reconstruct.app.data.auth.SessionState
import lab.reconstruct.app.data.local.DownloadEntity
import lab.reconstruct.app.data.local.JobEntity
import lab.reconstruct.app.data.local.UploadEntity

data class LabUiState(
    val session: SessionState = SessionState.Unknown,
    val settings: LabSettings? = null,
    val systemStatus: SystemStatusDto? = null,
    val statusError: String? = null,
    val selectedFile: LocalFileInfo? = null,
    val hashing: Boolean = false,
    val busy: Boolean = false,
    val message: String? = null,
    val uploads: List<UploadEntity> = emptyList(),
    val cachedJobs: List<JobEntity> = emptyList(),
    val jobs: List<JobDto> = emptyList(),
    val currentJob: JobDto? = null,
    val logs: List<LogDto> = emptyList(),
    val summary: SummaryDto? = null,
    val treePath: String = "",
    val tree: List<TreeEntryDto> = emptyList(),
    val download: DownloadEntity? = null,
    val downloadError: String? = null,
)

/**
 * One view model for the whole shell. Screens are stateless composables fed from
 * [LabUiState]; every action here performs a real network or storage operation and
 * surfaces the server's own error code when something fails.
 */
class LabViewModel(app: Application) : AndroidViewModel(app) {

    private val container = (app as LabApplication).container
    private val _state = MutableStateFlow(LabUiState())
    val state: StateFlow<LabUiState> = _state.asStateFlow()

    private var jobWatcher: Job? = null
    private var lastLogSeq = 0

    init {
        container.auth.restore()
        viewModelScope.launch {
            container.auth.state.collect { session -> _state.update { it.copy(session = session) } }
        }
        viewModelScope.launch {
            container.settings.flow.collect { settings -> _state.update { it.copy(settings = settings) } }
        }
        viewModelScope.launch {
            container.uploads.uploads.collect { list -> _state.update { it.copy(uploads = list) } }
        }
        viewModelScope.launch {
            container.jobs.cached.collect { list -> _state.update { it.copy(cachedJobs = list) } }
        }
        refreshSystemStatus()
    }

    // ------------------------------------------------------------------ session
    fun signIn(email: String, password: String, register: Boolean) {
        if (email.isBlank() || password.length < 8) {
            _state.update { it.copy(message = "Enter an email and a password of at least 8 characters.") }
            return
        }
        viewModelScope.launch {
            _state.update { it.copy(busy = true, message = null) }
            val result = if (register) container.auth.register(email, password)
            else container.auth.login(email, password)
            _state.update {
                it.copy(busy = false, message = result.exceptionOrNull()?.let(::describe))
            }
            if (result.isSuccess) {
                refreshSystemStatus()
                refreshJobs()
            }
        }
    }

    fun signOut() {
        container.auth.signOut()
        _state.update { it.copy(jobs = emptyList(), currentJob = null, logs = emptyList()) }
    }

    // ------------------------------------------------------------------- status
    fun refreshSystemStatus() {
        viewModelScope.launch {
            runCatching { container.apiClient.api().systemStatus() }
                .onSuccess { status -> _state.update { it.copy(systemStatus = status, statusError = null) } }
                .onFailure { error ->
                    _state.update { it.copy(systemStatus = null, statusError = describe(error)) }
                }
        }
    }

    // ---------------------------------------------------------------- apk picking
    fun selectApk(uri: Uri) {
        viewModelScope.launch {
            _state.update { it.copy(hashing = true, message = null, selectedFile = null) }
            val info = withContext(Dispatchers.IO) {
                val base = SafFiles.query(getApplication(), uri)
                val packageInfo = SafFiles.readPackageInfo(getApplication(), uri)
                val digest = SafFiles.sha256(getApplication(), uri)
                base.copy(
                    sha256 = digest,
                    packageName = packageInfo.first,
                    versionName = packageInfo.second,
                    versionCode = packageInfo.third,
                )
            }
            if (info.sizeBytes <= 0) {
                _state.update { it.copy(hashing = false, message = "That file has no readable size.") }
                return@launch
            }
            val limit = _state.value.systemStatus?.maxUploadBytes
            if (limit != null && info.sizeBytes > limit) {
                _state.update {
                    it.copy(hashing = false, message = "The file is larger than the server's ${Formatters.bytes(limit)} limit.")
                }
                return@launch
            }
            _state.update { it.copy(hashing = false, selectedFile = info) }
        }
    }

    fun clearSelection() = _state.update { it.copy(selectedFile = null) }

    fun startUpload(onStarted: () -> Unit) {
        val file = _state.value.selectedFile ?: return
        viewModelScope.launch {
            _state.update { it.copy(busy = true, message = null) }
            runCatching { container.uploads.createAndStart(file) }
                .onSuccess { upload ->
                    _state.update { it.copy(busy = false, selectedFile = null, message = "Upload queued: ${upload.id}") }
                    onStarted()
                }
                .onFailure { error ->
                    _state.update { it.copy(busy = false, message = describe(error)) }
                }
        }
    }

    // ------------------------------------------------------------------- uploads
    fun pauseUpload(uploadId: String) {
        container.uploads.pause(uploadId)
        _state.update { it.copy(message = "Upload paused. It will resume from the last verified chunk.") }
    }

    fun resumeUpload(uploadId: String) {
        viewModelScope.launch {
            runCatching { container.uploads.resume(uploadId) }
                .onSuccess { _state.update { it.copy(message = "Resuming upload…") } }
                .onFailure { error -> _state.update { it.copy(message = describe(error)) } }
        }
    }

    fun syncUpload(uploadId: String) {
        viewModelScope.launch { runCatching { container.uploads.refreshFromServer(uploadId) } }
    }

    fun deleteUpload(uploadId: String) {
        viewModelScope.launch {
            runCatching { container.uploads.delete(uploadId) }
                .onFailure { error -> _state.update { it.copy(message = describe(error)) } }
        }
    }

    // ---------------------------------------------------------------------- jobs
    fun refreshJobs() {
        viewModelScope.launch {
            runCatching { container.jobs.refreshList() }
                .onSuccess { jobs -> _state.update { it.copy(jobs = jobs) } }
                .onFailure { error -> _state.update { it.copy(message = describe(error)) } }
        }
    }

    fun openJob(jobId: String) {
        viewModelScope.launch {
            _state.update { it.copy(busy = true, logs = emptyList()) }
            lastLogSeq = 0
            runCatching { container.jobs.job(jobId) }
                .onSuccess { job ->
                    _state.update { it.copy(busy = false, currentJob = job) }
                    loadLogs(jobId)
                    loadSummary(jobId)
                    watchJob(jobId)
                }
                .onFailure { error -> _state.update { it.copy(busy = false, message = describe(error)) } }
        }
    }

    private fun watchJob(jobId: String) {
        jobWatcher?.cancel()
        jobWatcher = viewModelScope.launch {
            var terminal = false
            while (!terminal) {
                val result = runCatching { container.jobs.status(jobId) }
                result.onSuccess { status ->
                    val current = _state.value.currentJob
                    _state.update {
                        it.copy(
                            currentJob = current?.copy(
                                status = status.status,
                                stage = status.stage,
                                stageIndex = status.stageIndex,
                                stageTotal = status.stageTotal,
                                progress = status.progress,
                                progressDeterminate = status.progressDeterminate,
                                rebuildStatus = status.rebuildStatus,
                                errorCode = status.errorCode,
                                errorMessage = status.errorMessage,
                            )
                        )
                    }
                    terminal = status.status in TERMINAL
                }.onFailure {
                    // Transient poll failure: keep the last known state and retry.
                }
                loadLogs(jobId)
                if (terminal) {
                    runCatching { container.jobs.job(jobId) }.onSuccess { job ->
                        _state.update { it.copy(currentJob = job) }
                    }
                    loadSummary(jobId)
                    refreshJobs()
                    break
                }
                delay(1_500)
            }
        }
    }

    private fun loadLogs(jobId: String) {
        viewModelScope.launch {
            runCatching { container.jobs.logs(jobId, lastLogSeq) }
                .onSuccess { rows ->
                    if (rows.isNotEmpty()) {
                        lastLogSeq = rows.last().seq
                        _state.update { it.copy(logs = (it.logs + rows).takeLast(2_000)) }
                    }
                }
        }
    }

    private fun loadSummary(jobId: String) {
        viewModelScope.launch {
            runCatching { container.jobs.summary(jobId) }
                .onSuccess { summary -> _state.update { it.copy(summary = summary) } }
        }
    }

    fun retryJob(jobId: String) {
        viewModelScope.launch {
            runCatching { container.jobs.retry(jobId) }
                .onSuccess {
                    _state.update { it.copy(message = "Job re-queued.") }
                    openJob(jobId)
                }
                .onFailure { error -> _state.update { it.copy(message = describe(error)) } }
        }
    }

    fun deleteJob(jobId: String) {
        viewModelScope.launch {
            runCatching { container.jobs.delete(jobId) }
                .onSuccess {
                    _state.update { it.copy(currentJob = null, message = "Job deleted.") }
                    refreshJobs()
                }
                .onFailure { error -> _state.update { it.copy(message = describe(error)) } }
        }
    }

    // ------------------------------------------------------------------- tree
    fun openTree(jobId: String, path: String) {
        viewModelScope.launch {
            runCatching { container.jobs.tree(jobId, path) }
                .onSuccess { entries -> _state.update { it.copy(tree = entries, treePath = path) } }
                .onFailure { error -> _state.update { it.copy(message = describe(error)) } }
        }
    }

    // --------------------------------------------------------------- downloads
    fun observeDownload(jobId: String) {
        viewModelScope.launch {
            container.downloads.observe(jobId).collect { entity ->
                _state.update { it.copy(download = entity) }
            }
        }
    }

    fun startDownload(jobId: String, destination: Uri) {
        val job = _state.value.currentJob
        val size = job?.outputZipSize ?: _state.value.summary?.reconstructedSize ?: 0L
        val sha = job?.outputZipSha256
        viewModelScope.launch {
            runCatching {
                container.downloads.start(jobId, destination, "reconstructed.zip", size, sha)
            }.onSuccess {
                observeDownload(jobId)
                _state.update { it.copy(downloadError = null) }
            }.onFailure { error ->
                _state.update { it.copy(downloadError = describe(error)) }
            }
        }
    }

    // ------------------------------------------------------------------ settings
    fun setBaseUrl(value: String) = viewModelScope.launch { container.settings.setBaseUrl(value) }
    fun setChunkSize(bytes: Int) = viewModelScope.launch { container.settings.setChunkSize(bytes) }
    fun setWifiOnly(value: Boolean) = viewModelScope.launch { container.settings.setWifiOnly(value) }

    fun clearMessage() = _state.update { it.copy(message = null) }

    fun probeConnection() {
        viewModelScope.launch {
            _state.update { it.copy(busy = true) }
            val ok = runCatching { container.apiClient.api().systemStatus() }.isSuccess
            _state.update {
                it.copy(busy = false, message = if (ok) "Backend reachable." else "Backend not reachable with this URL.")
            }
            refreshSystemStatus()
        }
    }

    private fun describe(error: Throwable): String = when (error) {
        is ApiException -> "${error.code}: ${error.message}"
        else -> error.message ?: error::class.java.simpleName
    }

    companion object {
        val TERMINAL = setOf("COMPLETED", "PARTIAL", "FAILED", "CANCELLED")
    }
}
