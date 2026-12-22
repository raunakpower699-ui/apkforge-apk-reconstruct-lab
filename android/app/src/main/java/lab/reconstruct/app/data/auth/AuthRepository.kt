package lab.reconstruct.app.data.auth

import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import lab.reconstruct.app.data.api.ApiClient
import lab.reconstruct.app.data.api.LoginRequest
import lab.reconstruct.app.data.api.RegisterRequest

sealed interface SessionState {
    data object Unknown : SessionState
    data object SignedOut : SessionState
    data class SignedIn(val email: String?) : SessionState
}

class AuthRepository(private val apiClient: ApiClient, private val vault: TokenVault) {

    private val _state = MutableStateFlow<SessionState>(SessionState.Unknown)
    val state: StateFlow<SessionState> = _state.asStateFlow()

    fun restore() {
        _state.value = if (vault.isSignedIn()) SessionState.SignedIn(vault.email()) else SessionState.SignedOut
    }

    suspend fun register(email: String, password: String): Result<Unit> = runCatching {
        val tokens = apiClient.plain().register(RegisterRequest(email.trim(), password))
        vault.saveTokens(tokens.accessToken, tokens.refreshToken, email.trim())
        _state.value = SessionState.SignedIn(email.trim())
    }

    suspend fun login(email: String, password: String): Result<Unit> = runCatching {
        val tokens = apiClient.plain().login(LoginRequest(email.trim(), password))
        vault.saveTokens(tokens.accessToken, tokens.refreshToken, email.trim())
        _state.value = SessionState.SignedIn(email.trim())
    }

    fun signOut() {
        vault.clear()
        _state.value = SessionState.SignedOut
    }
}
