package lab.reconstruct.app.data.api

import android.content.Context
import com.google.gson.Gson
import com.google.gson.JsonParser
import kotlinx.coroutines.runBlocking
import lab.reconstruct.app.BuildConfig
import lab.reconstruct.app.core.SettingsStore
import lab.reconstruct.app.data.auth.TokenVault
import okhttp3.Authenticator
import okhttp3.Interceptor
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.Route
import okhttp3.logging.HttpLoggingInterceptor
import retrofit2.Retrofit
import retrofit2.converter.gson.GsonConverterFactory
import java.util.concurrent.TimeUnit

/**
 * Builds Retrofit against the base URL currently configured in Settings.
 *
 * A 401 triggers a single refresh attempt through [TokenAuthenticator]; if the
 * refresh token is gone the session is cleared and the caller sees the 401.
 */
class ApiClient(
    private val context: Context,
    private val settings: SettingsStore,
    private val vault: TokenVault,
) {

    private val gson = Gson()
    @Volatile private var cachedBaseUrl: String? = null
    @Volatile private var cachedApi: LabApi? = null

    private val authInterceptor = Interceptor { chain ->
        val builder: Request.Builder = chain.request().newBuilder()
            .header("Accept", "application/json")
            .header("User-Agent", "APKReconstructLab/${BuildConfig.VERSION_NAME} (Android)")
        vault.accessToken()?.let { builder.header("Authorization", "Bearer $it") }
        chain.proceed(builder.build())
    }

    private inner class TokenAuthenticator : Authenticator {
        override fun authenticate(route: Route?, response: Response): Request? {
            if (response.request.header("Authorization") == null) return null
            if (responseCount(response) > 1) return null
            val refresh = vault.refreshToken() ?: return null
            val newTokens = runCatching {
                runBlocking { plainApi().refresh(RefreshRequest(refresh)) }
            }.getOrNull() ?: run {
                vault.clear()
                return null
            }
            vault.saveTokens(newTokens.accessToken, newTokens.refreshToken, vault.email())
            return response.request.newBuilder()
                .header("Authorization", "Bearer ${newTokens.accessToken}")
                .build()
        }

        private fun responseCount(response: Response): Int {
            var count = 1
            var prior = response.priorResponse
            while (prior != null) {
                count++
                prior = prior.priorResponse
            }
            return count
        }
    }

    private val baseClient: OkHttpClient by lazy {
        val builder = OkHttpClient.Builder()
            .connectTimeout(30, TimeUnit.SECONDS)
            .readTimeout(120, TimeUnit.SECONDS)
            .writeTimeout(120, TimeUnit.SECONDS)
            .retryOnConnectionFailure(true)
            .addInterceptor(authInterceptor)
            .authenticator(TokenAuthenticator())
        if (BuildConfig.DEBUG) {
            builder.addInterceptor(
                HttpLoggingInterceptor().apply { level = HttpLoggingInterceptor.Level.BASIC }
            )
        }
        builder.build()
    }

    suspend fun api(): LabApi {
        val base = settings.current().baseUrl
        val current = cachedApi
        if (current != null && cachedBaseUrl == base) return current
        val created = Retrofit.Builder()
            .baseUrl(base)
            .client(baseClient)
            .addConverterFactory(GsonConverterFactory.create(gson))
            .build()
            .create(LabApi::class.java)
        cachedApi = created
        cachedBaseUrl = base
        return created
    }

    /** No auth, no authenticator: used for login/register/refresh. */
    private fun plainApi(): LabApi {
        val base = cachedBaseUrl ?: runBlocking { settings.current().baseUrl }
        val client = OkHttpClient.Builder()
            .connectTimeout(30, TimeUnit.SECONDS)
            .readTimeout(60, TimeUnit.SECONDS)
            .build()
        return Retrofit.Builder()
            .baseUrl(base)
            .client(client)
            .addConverterFactory(GsonConverterFactory.create(gson))
            .build()
            .create(LabApi::class.java)
    }

    fun plain(): LabApi = plainApi()

    /** Turns a failed HTTP response into an [ApiException] carrying the server's code. */
    fun errorFrom(response: retrofit2.Response<*>): ApiException {
        val raw = runCatching { response.errorBody()?.string() }.getOrNull().orEmpty()
        val parsed = runCatching {
            val body = JsonParser.parseString(raw).asJsonObject
            val error = body.getAsJsonObject("error")
            ApiErrorBody(error.get("code")?.asString, error.get("message")?.asString)
        }.getOrNull()
        return ApiException(
            code = parsed?.code ?: "HTTP_${response.code()}",
            message = parsed?.message ?: "Request failed with HTTP ${response.code()}.",
            httpStatus = response.code(),
        )
    }
}
