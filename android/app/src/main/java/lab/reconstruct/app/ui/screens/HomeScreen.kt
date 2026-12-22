package lab.reconstruct.app.ui.screens

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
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
import lab.reconstruct.app.ui.components.BusyRow
import lab.reconstruct.app.ui.components.Divider
import lab.reconstruct.app.ui.components.LabScreen
import lab.reconstruct.app.ui.components.MetadataRow
import lab.reconstruct.app.ui.components.Notice
import lab.reconstruct.app.ui.components.PrimaryAction
import lab.reconstruct.app.ui.components.SecondaryAction
import lab.reconstruct.app.ui.components.SectionHeader
import lab.reconstruct.app.ui.components.StatusPill
import lab.reconstruct.app.ui.components.Tone

@Composable
fun HomeScreen(
    state: LabUiState,
    onSelectApk: () -> Unit,
    onOpenUploads: () -> Unit,
    onOpenJobs: () -> Unit,
    onOpenProjects: () -> Unit,
    onRefresh: () -> Unit,
) {
    val status = state.systemStatus
    LabScreen(
        title = "APK Reconstruct Lab",
        subtitle = "Analyze APKs. Reconstruct recoverable project structure. Export ZIP.",
        actions = {
            SecondaryAction(text = "Refresh", onClick = onRefresh)
        },
    ) {
        Spacer(Modifier.height(24.dp))
        PrimaryAction(text = "Select APK", onClick = onSelectApk, modifier = Modifier.fillMaxWidth())
        Spacer(Modifier.height(10.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            SecondaryAction(text = "Uploads", onClick = onOpenUploads, modifier = Modifier.weight(1f))
            SecondaryAction(text = "Jobs", onClick = onOpenJobs, modifier = Modifier.weight(1f))
            SecondaryAction(text = "Projects", onClick = onOpenProjects, modifier = Modifier.weight(1f))
        }

        SectionHeader("System")
        Divider()
        Row(
            modifier = Modifier.fillMaxWidth().height(44.dp),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            StatusPill(
                label = if (status != null) "Backend connected" else "Backend offline",
                tone = if (status != null) Tone.SUCCESS else Tone.ERROR,
            )
            StatusPill(
                label = if (status?.storage == "available") "Storage available" else "Storage low",
                tone = if (status?.storage == "available") Tone.SUCCESS else Tone.ERROR,
            )
            StatusPill(
                label = if (status?.queue == "processing") "Queue processing" else "Queue idle",
                tone = if (status?.queue == "processing") Tone.ACCENT else Tone.NEUTRAL,
            )
        }
        Divider()
        if (status != null) {
            MetadataRow("Free storage", Formatters.bytes(status.freeBytes))
            MetadataRow("Active jobs", status.activeJobs.toString())
            MetadataRow("Queued jobs", status.queuedJobs.toString())
            MetadataRow("Upload limit", Formatters.bytes(status.maxUploadBytes))
            MetadataRow("Concurrency", status.maxConcurrentJobs.toString())
            val tools = status.toolchain?.tools?.filter { it.available }?.map { it.name }.orEmpty()
            MetadataRow("Decompilers", if (tools.isEmpty()) "none on server" else tools.joinToString(", "))
        } else if (state.statusError != null) {
            Notice(state.statusError, Tone.ERROR)
        } else {
            BusyRow("Contacting backend…")
        }

        if (state.uploads.any { it.status == "UPLOADING" || it.status == "CREATED" || it.status == "FAILED" }) {
            SectionHeader("Unfinished uploads")
            state.uploads
                .filter { it.status in setOf("UPLOADING", "CREATED", "FAILED") }
                .forEach { upload ->
                    Column(Modifier.fillMaxWidth()) {
                        Text(upload.filename, style = MaterialTheme.typography.titleMedium)
                        Text(
                            "${Formatters.bytes(upload.receivedBytes)} / ${Formatters.bytes(upload.size)} · ${upload.status}",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                        Spacer(Modifier.height(8.dp))
                    }
                }
        }
        Spacer(Modifier.height(16.dp))
        Text(
            "Output is a reconstruction recovered from a compiled APK, not the original developer source.",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}
