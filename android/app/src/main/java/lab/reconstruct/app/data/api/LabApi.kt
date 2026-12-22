package lab.reconstruct.app.data.api

import okhttp3.MultipartBody
import okhttp3.RequestBody
import okhttp3.ResponseBody
import retrofit2.Response
import retrofit2.http.Body
import retrofit2.http.DELETE
import retrofit2.http.GET
import retrofit2.http.Header
import retrofit2.http.Multipart
import retrofit2.http.POST
import retrofit2.http.Part
import retrofit2.http.Path
import retrofit2.http.Query
import retrofit2.http.Streaming

interface LabApi {

    @POST("api/v1/auth/register")
    suspend fun register(@Body body: RegisterRequest): TokenResponse

    @POST("api/v1/auth/login")
    suspend fun login(@Body body: LoginRequest): TokenResponse

    @POST("api/v1/auth/refresh")
    suspend fun refresh(@Body body: RefreshRequest): TokenResponse

    @GET("api/v1/auth/me")
    suspend fun me(): UserDto

    @GET("api/v1/system/status")
    suspend fun systemStatus(): SystemStatusDto

    @POST("api/v1/uploads")
    suspend fun createUpload(@Body body: UploadCreateRequest): UploadDto

    @GET("api/v1/uploads")
    suspend fun listUploads(@Query("unfinished") unfinished: Boolean = false): List<UploadDto>

    @GET("api/v1/uploads/{id}")
    suspend fun getUpload(@Path("id") id: String): UploadDetailDto

    @Multipart
    @POST("api/v1/uploads/{id}/parts")
    suspend fun uploadPart(
        @Path("id") id: String,
        @Part("part_number") partNumber: RequestBody,
        @Part("sha256") sha256: RequestBody,
        @Part data: MultipartBody.Part,
    ): PartAckDto

    @POST("api/v1/uploads/{id}/complete")
    suspend fun completeUpload(@Path("id") id: String, @Body body: CompleteRequest): UploadDto

    @DELETE("api/v1/uploads/{id}")
    suspend fun deleteUpload(@Path("id") id: String)

    @POST("api/v1/jobs")
    suspend fun createJob(@Body body: JobCreateRequest): JobDto

    @GET("api/v1/jobs")
    suspend fun listJobs(@Query("status") status: String? = null): List<JobDto>

    @GET("api/v1/jobs/{id}")
    suspend fun getJob(@Path("id") id: String): JobDto

    @GET("api/v1/jobs/{id}/status")
    suspend fun jobStatus(@Path("id") id: String): JobStatusDto

    @GET("api/v1/jobs/{id}/logs")
    suspend fun jobLogs(@Path("id") id: String, @Query("after_seq") afterSeq: Int = 0): List<LogDto>

    @GET("api/v1/jobs/{id}/summary")
    suspend fun jobSummary(@Path("id") id: String): SummaryDto

    @GET("api/v1/jobs/{id}/tree")
    suspend fun jobTree(@Path("id") id: String, @Query("path") path: String = ""): List<TreeEntryDto>

    @POST("api/v1/jobs/{id}/retry")
    suspend fun retryJob(@Path("id") id: String): JobDto

    @DELETE("api/v1/jobs/{id}")
    suspend fun deleteJob(@Path("id") id: String)

    /** Used only by the resumable downloader; the body is streamed, never buffered. */
    @Streaming
    @GET("api/v1/jobs/{id}/download")
    suspend fun download(@Path("id") id: String, @Header("Range") range: String?): Response<ResponseBody>
}
