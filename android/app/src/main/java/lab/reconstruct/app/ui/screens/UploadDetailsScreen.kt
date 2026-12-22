package lab.reconstruct.app.ui.screens

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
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
import lab.reconstruct.app.ui.components.Divider
import lab.reconstruct.app.ui.components.LabProgress
import lab.reconstruct.app.ui.components.LabScreen
import lab.reconstruct.app.ui.components.MetadataRow
import lab.reconstruct.app.ui.components.SecondaryAction
import lab.reconstruct.app.ui.components.SectionHeader
import lab.reconstruct.app.ui.components.StatusPill
import lab.reconstruct.app.ui.components.Tone

@Composable
fun UploadDetailsScreen(
    state: LabUiState,
    uploadId: String,
    onBack: () -> Unit,
    onResume: (String) -> Unit,
    onPause: (String) -> Unit,
    onSync: (String) -> Unit,
    onDelete: (String) -> Unit,
) {
    val upload = state.uploads.firstOrNull { it.id == uploadId }
    LabScreen(
        title = "Upload",
        subtitle = uploadId,
        actions = { SecondaryAction(text = "Back", onClick = onBack) },
    ) {
        if (upload == null) {
            Text("This upload is no longer tracked on the device.", style = MaterialTheme.typography.bodyMedium)
            return@LabScreen
        }
        Spacer(Modifier.height(12.dp))
        StatusPill(
            label = upload.status,
            tone = when (upload.status) {
                "COMPLETED" -> Tone.SUCCESS
                "FAILED" -> Tone.ERROR
                "UPLOADING" -> Tone.ACCENT
                else -> Tone.NEUTRAL
            },
        )
        SectionHeader("Progress")
        Divider()
        val percent = if (upload.size > 0) ((upload.receivedBytes * 100) / upload.size).toInt() else 0
        LabProgress("${upload.receivedParts} of ${upload.totalParts} chunks verified", percent, true)
        Spacer(Modifier.height(10.dp))
        MetadataRow("Filename", upload.filename)
        MetadataRow("Size", Formatters.bytes(upload.size))
        MetadataRow("Transferred", Formatters.bytes(upload.receivedBytes))
        MetadataRow("Chunk size", Formatters.bytes(upload.chunkSize.toLong()))
        MetadataRow("SHA-256", upload.sha256 ?: "not recorded", mono = true)
        MetadataRow("Last activity", Formatters.timestamp(java.time.Instant.ofEpochMilli(upload.lastActivityAt).toString()))

        SectionHeader("Actions")
        Divider()
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
            SecondaryAction(text = "Resume", onClick = { onResume(upload.id) })
            SecondaryAction(text = "Pause", onClick = { onPause(upload.id) })
            SecondaryAction(text = "Sync", onClick = { onSync(upload.id) })
        }
        Spacer(Modifier.height(8.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
            SecondaryAction(text = "Delete upload", onClick = { onDelete(upload.id) })
        }
        Spacer(Modifier.height(16.dp))
        Text(
            "Resume asks the server which parts it already holds and sends only the missing ones.",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}
