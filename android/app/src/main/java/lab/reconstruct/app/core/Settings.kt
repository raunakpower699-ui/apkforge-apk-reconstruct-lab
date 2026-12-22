package lab.reconstruct.app.core

import android.content.Context
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.intPreferencesKey
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import lab.reconstruct.app.BuildConfig

private val Context.dataStore by preferencesDataStore(name = "lab-settings")

data class LabSettings(
    val baseUrl: String,
    val chunkSizeBytes: Int,
    val wifiOnly: Boolean,
    val keepScreenOnWhileUploading: Boolean,
)

class SettingsStore(private val context: Context) {

    private object Keys {
        val baseUrl = stringPreferencesKey("base_url")
        val chunkSize = intPreferencesKey("chunk_size_bytes")
        val wifiOnly = booleanPreferencesKey("wifi_only")
        val keepScreenOn = booleanPreferencesKey("keep_screen_on")
    }

    val flow: Flow<LabSettings> = context.dataStore.data.map { prefs ->
        LabSettings(
            baseUrl = prefs[Keys.baseUrl] ?: BuildConfig.DEFAULT_BASE_URL,
            chunkSizeBytes = prefs[Keys.chunkSize] ?: BuildConfig.DEFAULT_CHUNK_BYTES,
            wifiOnly = prefs[Keys.wifiOnly] ?: true,
            keepScreenOnWhileUploading = prefs[Keys.keepScreenOn] ?: false,
        )
    }

    suspend fun current(): LabSettings = flow.first()

    suspend fun setBaseUrl(value: String) = context.dataStore.edit { prefs ->
        prefs[Keys.baseUrl] = normaliseUrl(value)
    }

    suspend fun setChunkSize(bytes: Int) = context.dataStore.edit { prefs ->
        prefs[Keys.chunkSize] = bytes.coerceIn(1 shl 20, 64 shl 20)
    }

    suspend fun setWifiOnly(value: Boolean) = context.dataStore.edit { prefs ->
        prefs[Keys.wifiOnly] = value
    }

    suspend fun setKeepScreenOn(value: Boolean) = context.dataStore.edit { prefs ->
        prefs[Keys.keepScreenOn] = value
    }

    private fun normaliseUrl(raw: String): String {
        val trimmed = raw.trim()
        if (trimmed.isEmpty()) return BuildConfig.DEFAULT_BASE_URL
        val withScheme = if (trimmed.startsWith("http")) trimmed else "https://$trimmed"
        return if (withScheme.endsWith("/")) withScheme else "$withScheme/"
    }
}
