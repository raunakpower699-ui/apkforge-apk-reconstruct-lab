package lab.reconstruct.app.ui.screens

import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import lab.reconstruct.app.core.Formatters
import lab.reconstruct.app.ui.LabUiState
import lab.reconstruct.app.ui.components.BusyRow
import lab.reconstruct.app.ui.components.Divider
import lab.reconstruct.app.ui.components.LabScreen
import lab.reconstruct.app.ui.components.MetadataRow
import lab.reconstruct.app.ui.components.PrimaryAction
import lab.reconstruct.app.ui.components.SecondaryAction
import lab.reconstruct.app.ui.components.SectionHeader

@Composable
fun ApkDetailsScreen(
    state: LabUiState,
    onPickAgain: () -> Unit,
    onStartUpload: () -> Unit,
    onBack: () -> Unit,
) {
    val file = state.selectedFile
    LabScreen(
        title = "APK details",
        subtitle = "Nothing is uploaded until you start the transfer.",
        actions = { SecondaryAction(text = "Back", onClick = onBack) },
    ) {
        if (file == null) {
            if (state.hashing) BusyRow("Hashing the selected file…")
            else Text("No file selected.", style = MaterialTheme.typography.bodyMedium)
            Spacer(Modifier.height(16.dp))
            PrimaryAction(text = "Select APK", onClick = onPickAgain, modifier = Modifier.fillMaxWidth())
            return@LabScreen
        }
        SectionHeader("File")
        Divider()
        MetadataRow("Filename", file.displayName)
        MetadataRow("Size", Formatters.bytes(file.sizeBytes))
        MetadataRow("MIME type", file.mimeType)
        MetadataRow("Last modified", file.lastModified?.let { Formatters.timestamp(java.time.Instant.ofEpochMilli(it).toString()) } ?: "unknown")
        MetadataRow("SHA-256", file.sha256 ?: "not computed", mono = true)

        SectionHeader("Package")
        Divider()
        MetadataRow("Package name", file.packageName ?: "not readable locally")
        MetadataRow("Version name", file.versionName ?: "not readable locally")
        MetadataRow("Version code", file.versionCode?.toString() ?: "not readable locally")

        Spacer(Modifier.height(24.dp))
        PrimaryAction(
            text = "Start upload",
            onClick = onStartUpload,
            enabled = !state.busy,
            modifier = Modifier.fillMaxWidth(),
        )
        Spacer(Modifier.height(8.dp))
        SecondaryAction(text = "Choose a different APK", onClick = onPickAgain, modifier = Modifier.fillMaxWidth())
        Spacer(Modifier.height(16.dp))
        Text(
            "Chunk size: ${Formatters.bytes(state.settings?.chunkSizeBytes?.toLong())}. " +
                "Interrupted transfers resume from the last verified chunk.",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}
