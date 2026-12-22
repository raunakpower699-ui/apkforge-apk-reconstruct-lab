package lab.reconstruct.app.ui.screens

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import lab.reconstruct.app.BuildConfig
import lab.reconstruct.app.core.Formatters
import lab.reconstruct.app.ui.LabUiState
import lab.reconstruct.app.ui.components.Divider
import lab.reconstruct.app.ui.components.LabScreen
import lab.reconstruct.app.ui.components.MetadataRow
import lab.reconstruct.app.ui.components.PrimaryAction
import lab.reconstruct.app.ui.components.SecondaryAction
import lab.reconstruct.app.ui.components.SectionHeader

@Composable
fun SettingsScreen(
    state: LabUiState,
    onSaveUrl: (String) -> Unit,
    onProbe: () -> Unit,
    onChunkSize: (Int) -> Unit,
    onWifiOnly: (Boolean) -> Unit,
    onSignOut: () -> Unit,
) {
    val settings = state.settings
    var url by remember(settings?.baseUrl) { mutableStateOf(settings?.baseUrl ?: BuildConfig.DEFAULT_BASE_URL) }
    LabScreen(title = "Settings", subtitle = "Server, transfer behaviour and session.") {
        SectionHeader("Backend")
        Divider()
        OutlinedTextField(
            value = url,
            onValueChange = { url = it },
            label = { Text("Base URL") },
            singleLine = true,
            modifier = Modifier.fillMaxWidth(),
        )
        Spacer(Modifier.height(10.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
            PrimaryAction(text = "Save", onClick = { onSaveUrl(url) })
            SecondaryAction(text = "Test connection", onClick = onProbe)
        }
        Spacer(Modifier.height(12.dp))
        MetadataRow("Session", state.session.emailOrNull() ?: "signed out")
        MetadataRow("Server version", state.systemStatus?.let { "reachable" } ?: "unknown")
        val tools = state.systemStatus?.toolchain?.tools?.filter { it.available }?.map { it.name }.orEmpty()
        MetadataRow("Decompilers on server", if (tools.isEmpty()) "none" else tools.joinToString(", "))

        SectionHeader("Transfers")
        Divider()
        Text(
            "Chunk size: ${Formatters.bytes(settings?.chunkSizeBytes?.toLong())}",
            style = MaterialTheme.typography.bodyMedium,
        )
        Spacer(Modifier.height(8.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            listOf(8, 16, 32, 64).forEach { mb ->
                SecondaryAction(
                    text = "${mb} MB",
                    onClick = { onChunkSize(mb * 1024 * 1024) },
                    enabled = settings?.chunkSizeBytes != mb * 1024 * 1024,
                )
            }
        }
        Spacer(Modifier.height(12.dp))
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Text("Upload on unmetered networks only", style = MaterialTheme.typography.bodyMedium)
            Switch(
                checked = settings?.wifiOnly ?: true,
                onCheckedChange = onWifiOnly,
            )
        }

        SectionHeader("Session")
        Divider()
        SecondaryAction(text = "Sign out", onClick = onSignOut)
        Spacer(Modifier.height(20.dp))
        Text(
            "Version ${BuildConfig.VERSION_NAME}. Tokens are stored in the Android Keystore; the app never " +
                "keeps a second copy of an APK on disk.",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}

private fun lab.reconstruct.app.data.auth.SessionState.emailOrNull(): String? =
    (this as? lab.reconstruct.app.data.auth.SessionState.SignedIn)?.email
