package lab.reconstruct.app.ui.screens

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import lab.reconstruct.app.core.Formatters
import lab.reconstruct.app.ui.LabUiState
import lab.reconstruct.app.ui.components.Divider
import lab.reconstruct.app.ui.components.EmptyState
import lab.reconstruct.app.ui.components.LabProgress
import lab.reconstruct.app.ui.components.LabScreen
import lab.reconstruct.app.ui.components.PrimaryAction
import lab.reconstruct.app.ui.components.SecondaryAction
import lab.reconstruct.app.ui.components.SectionHeader
import lab.reconstruct.app.ui.components.StatusPill
import lab.reconstruct.app.ui.components.Tone

@Composable
fun UploadScreen(
    state: LabUiState,
    onSelectApk: () -> Unit,
    onOpenUpload: (String) -> Unit,
    onResume: (String) -> Unit,
    onPause: (String) -> Unit,
) {
    LabScreen(
        title = "Uploads",
        subtitle = "Chunked and resumable. Nothing restarts from zero after a drop.",
        actions = { SecondaryAction(text = "New upload", onClick = onSelectApk) },
    ) {
        if (state.uploads.isEmpty()) {
            EmptyState("No uploads on this device yet.")
            PrimaryAction(text = "Select APK", onClick = onSelectApk, modifier = Modifier.fillMaxWidth())
            return@LabScreen
        }
        SectionHeader("Transfers", trailing = "${state.uploads.size} total")
        state.uploads.forEach { upload ->
            Column(
                Modifier
                    .fillMaxWidth()
                    .clickable { onOpenUpload(upload.id) }
                    .padding(vertical = 12.dp),
            ) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                ) {
                    Text(upload.filename, style = MaterialTheme.typography.titleMedium)
                    StatusPill(
                        label = upload.status,
                        tone = when (upload.status) {
                            "COMPLETED" -> Tone.SUCCESS
                            "FAILED" -> Tone.ERROR
                            "UPLOADING" -> Tone.ACCENT
                            else -> Tone.NEUTRAL
                        },
                    )
                }
                Spacer(Modifier.height(6.dp))
                val percent = if (upload.size > 0) ((upload.receivedBytes * 100) / upload.size).toInt() else 0
                LabProgress(
                    stage = "${upload.receivedParts}/${upload.totalParts} parts · " +
                        "${Formatters.bytes(upload.receivedBytes)} / ${Formatters.bytes(upload.size)}",
                    progress = percent,
                    determinate = true,
                )
                Spacer(Modifier.height(8.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    if (upload.status == "UPLOADING" || upload.status == "CREATED") {
                        SecondaryAction(text = "Pause", onClick = { onPause(upload.id) })
                        SecondaryAction(text = "Resume", onClick = { onResume(upload.id) })
                    } else if (upload.status == "FAILED") {
                        SecondaryAction(text = "Resume", onClick = { onResume(upload.id) })
                    }
                }
            }
            Divider()
        }
    }
}
