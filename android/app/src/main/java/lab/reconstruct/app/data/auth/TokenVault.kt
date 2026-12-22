package lab.reconstruct.app.data.auth

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/**
 * Access/refresh tokens encrypted with an AES-GCM key that never leaves the
 * Android Keystore. Nothing sensitive is written to disk in the clear.
 */
class TokenVault(context: Context) {

    private val prefs = context.getSharedPreferences("lab-session", Context.MODE_PRIVATE)

    private fun secretKey(): SecretKey {
        val store = KeyStore.getInstance(KEYSTORE).apply { load(null) }
        (store.getEntry(ALIAS, null) as? KeyStore.SecretKeyEntry)?.let { return it.secretKey }
        val generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, KEYSTORE)
        generator.init(
            KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256)
                .build()
        )
        return generator.generateKey()
    }

    private fun encrypt(value: String): String {
        val cipher = Cipher.getInstance(TRANSFORMATION)
        cipher.init(Cipher.ENCRYPT_MODE, secretKey())
        val payload = cipher.iv + cipher.doFinal(value.toByteArray(Charsets.UTF_8))
        return Base64.encodeToString(payload, Base64.NO_WRAP)
    }

    private fun decrypt(encoded: String): String? = runCatching {
        val payload = Base64.decode(encoded, Base64.NO_WRAP)
        val iv = payload.copyOfRange(0, 12)
        val body = payload.copyOfRange(12, payload.size)
        val cipher = Cipher.getInstance(TRANSFORMATION)
        cipher.init(Cipher.DECRYPT_MODE, secretKey(), GCMParameterSpec(128, iv))
        String(cipher.doFinal(body), Charsets.UTF_8)
    }.getOrNull()

    fun saveTokens(access: String?, refresh: String?, email: String?) {
        val editor = prefs.edit()
        if (access == null) editor.remove(KEY_ACCESS) else editor.putString(KEY_ACCESS, encrypt(access))
        if (refresh == null) editor.remove(KEY_REFRESH) else editor.putString(KEY_REFRESH, encrypt(refresh))
        if (email == null) editor.remove(KEY_EMAIL) else editor.putString(KEY_EMAIL, encrypt(email))
        editor.apply()
    }

    fun accessToken(): String? = prefs.getString(KEY_ACCESS, null)?.let(::decrypt)
    fun refreshToken(): String? = prefs.getString(KEY_REFRESH, null)?.let(::decrypt)
    fun email(): String? = prefs.getString(KEY_EMAIL, null)?.let(::decrypt)
    fun isSignedIn(): Boolean = refreshToken() != null

    fun clear() {
        prefs.edit().clear().apply()
    }

    private companion object {
        const val KEYSTORE = "AndroidKeyStore"
        const val ALIAS = "lab-session-key"
        const val TRANSFORMATION = "AES/GCM/NoPadding"
        const val KEY_ACCESS = "access"
        const val KEY_REFRESH = "refresh"
        const val KEY_EMAIL = "email"
    }
}
