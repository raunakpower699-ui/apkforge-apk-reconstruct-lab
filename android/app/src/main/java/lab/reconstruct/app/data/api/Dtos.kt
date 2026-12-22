package lab.reconstruct.app.data.api

import com.google.gson.annotations.SerializedName

data class RegisterRequest(val email: String, val password: String, @SerializedName("display_name") val displayName: String = "")
data class LoginRequest(val email: String, val password: String)
data class RefreshRequest(@SerializedName("refresh_token") val refreshToken: String)

data class TokenResponse(
    @SerializedName("access_token") val accessToken: String,
    @SerializedName("refresh_token") val refreshToken: String,
    @SerializedName("expires_in") val expiresIn: Int,
)

data class UserDto(
    val id: String,
    val email: String,
    @SerializedName("display_name") val displayName: String?,
    @SerializedName("quota_bytes") val quotaBytes: Long,
    @SerializedName("used_bytes") val usedBytes: Long,
)

data class ToolStatusDto(val name: String, val available: Boolean, val version: String?, val note: String?)
data class ToolchainDto(val tools: List<ToolStatusDto> = emptyList(), val warnings: List<String> = emptyList())

data class SystemStatusDto(
    val backend: String,
    val storage: String,
    val queue: String,
    @SerializedName("free_bytes") val freeBytes: Long,
    @SerializedName("active_jobs") val activeJobs: Int,
    @SerializedName("queued_jobs") val queuedJobs: Int,
    @SerializedName("max_upload_bytes") val maxUploadBytes: Long,
    @SerializedName("max_concurrent_jobs") val maxConcurrentJobs: Int,
    val toolchain: ToolchainDto? = null,
)

data class UploadCreateRequest(
    val filename: String,
    val size: Long,
    @SerializedName("mime_type") val mimeType: String,
    val sha256: String?,
    @SerializedName("chunk_size") val chunkSize: Int,
)

data class UploadDto(
    val id: String,
    val filename: String,
    val size: Long,
    val status: String,
    @SerializedName("chunk_size") val chunkSize: Int,
    @SerializedName("total_parts") val totalParts: Int,
    @SerializedName("received_parts") val receivedParts: Int,
    @SerializedName("received_bytes") val receivedBytes: Long,
    @SerializedName("created_at") val createdAt: String,
    @SerializedName("last_activity_at") val lastActivityAt: String,
)

data class UploadDetailDto(
    val id: String,
    val filename: String,
    val size: Long,
    val status: String,
    @SerializedName("chunk_size") val chunkSize: Int,
    @SerializedName("total_parts") val totalParts: Int,
    @SerializedName("received_parts") val receivedParts: Int,
    @SerializedName("received_bytes") val receivedBytes: Long,
    @SerializedName("received_part_numbers") val receivedPartNumbers: List<Int>,
    @SerializedName("missing_part_numbers") val missingPartNumbers: List<Int>,
    @SerializedName("percent_complete") val percentComplete: Double,
)

data class PartAckDto(
    @SerializedName("upload_id") val uploadId: String,
    @SerializedName("part_number") val partNumber: Int,
    val size: Long,
    val sha256: String,
    val duplicate: Boolean,
    @SerializedName("received_parts") val receivedParts: Int,
    @SerializedName("total_parts") val totalParts: Int,
    @SerializedName("received_bytes") val receivedBytes: Long,
)

data class CompleteRequest(val sha256: String?, @SerializedName("create_job") val createJob: Boolean = true)
data class JobCreateRequest(@SerializedName("upload_id") val uploadId: String)

data class JobDto(
    val id: String,
    @SerializedName("upload_id") val uploadId: String,
    val status: String,
    val stage: String,
    @SerializedName("stage_index") val stageIndex: Int,
    @SerializedName("stage_total") val stageTotal: Int,
    val progress: Int,
    @SerializedName("progress_determinate") val progressDeterminate: Boolean,
    @SerializedName("rebuild_status") val rebuildStatus: String,
    @SerializedName("package_name") val packageName: String?,
    @SerializedName("version_name") val versionName: String?,
    @SerializedName("version_code") val versionCode: Long?,
    @SerializedName("apk_sha256") val apkSha256: String?,
    @SerializedName("apk_size") val apkSize: Long?,
    @SerializedName("output_zip_size") val outputZipSize: Long?,
    @SerializedName("output_zip_sha256") val outputZipSha256: String?,
    @SerializedName("error_code") val errorCode: String?,
    @SerializedName("error_message") val errorMessage: String?,
    @SerializedName("warnings_count") val warningsCount: Int,
    @SerializedName("errors_count") val errorsCount: Int,
    val attempts: Int,
    @SerializedName("created_at") val createdAt: String,
    @SerializedName("started_at") val startedAt: String?,
    @SerializedName("completed_at") val completedAt: String?,
)

data class JobStatusDto(
    val id: String,
    val status: String,
    val stage: String,
    @SerializedName("stage_index") val stageIndex: Int,
    @SerializedName("stage_total") val stageTotal: Int,
    val progress: Int,
    @SerializedName("progress_determinate") val progressDeterminate: Boolean,
    @SerializedName("rebuild_status") val rebuildStatus: String,
    @SerializedName("error_code") val errorCode: String?,
    @SerializedName("error_message") val errorMessage: String?,
    @SerializedName("queue_position") val queuePosition: Int?,
)

data class LogDto(
    val seq: Int,
    val level: String,
    val stage: String,
    val message: String,
    @SerializedName("created_at") val createdAt: String,
)

data class SummaryDto(
    val id: String,
    val status: String,
    @SerializedName("package_name") val packageName: String?,
    @SerializedName("version_name") val versionName: String?,
    @SerializedName("apk_filename") val apkFilename: String?,
    @SerializedName("apk_size") val apkSize: Long?,
    @SerializedName("reconstructed_size") val reconstructedSize: Long?,
    @SerializedName("recovered_source_files") val recoveredSourceFiles: Int,
    @SerializedName("recovered_resource_files") val recoveredResourceFiles: Int,
    @SerializedName("native_libraries") val nativeLibraries: Int,
    val warnings: Int,
    val errors: Int,
    @SerializedName("rebuild_status") val rebuildStatus: String,
    @SerializedName("download_available") val downloadAvailable: Boolean,
)

data class TreeEntryDto(val name: String, val path: String, val type: String, val size: Long)

data class ApiErrorEnvelope(val error: ApiErrorBody?)
data class ApiErrorBody(val code: String?, val message: String?)

class ApiException(val code: String, override val message: String, val httpStatus: Int) : Exception(message)
