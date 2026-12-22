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
import lab.reconstruct.app.ui.components.Notice
import lab.reconstruct.app.ui.components.SecondaryAction
import lab.reconstruct.app.ui.components.SectionHeader
import lab.reconstruct.app.ui.components.StatusPill
import lab.reconstruct.app.ui.components.Tone

@Composable
fun JobDetailsScreen(
    state: LabUiState,
    jobId: String,
    onBack: () -> Unit,
    onViewLog: () -> Unit,
    onViewResult: () -> Unit,
    onRetry: () -> Unit,
    onDelete: () -> Unit,
) {
    val job = state.currentJob?.takeIf { it.id == jobId }
    LabScreen(
        title = "Job",
        subtitle = jobId,
        actions = { SecondaryAction(text = "Back", onClick = onBack) },
    ) {
        if (job == null) {
            Text("Loading job…", style = MaterialTheme.typography.bodyMedium)
            return@LabScreen
        }
        Spacer(Modifier.height(12.dp))
        StatusPill(
            label = job.status,
            tone = when (job.status) {
                "COMPLETED" -> Tone.SUCCESS
                "PARTIAL" -> Tone.ACCENT
                "FAILED" -> Tone.ERROR
                else -> Tone.ACCENT
            },
        )
        SectionHeader("Processing")
        Divider()
        LabProgress(
            stage = "Stage ${job.stageIndex.coerceAtLeast(1)} of ${job.stageTotal}: ${job.stage}",
            progress = job.progress,
            determinate = job.progressDeterminate,
        )
        Spacer(Modifier.height(12.dp))
        MetadataRow("Package", job.packageName ?: "pending")
        MetadataRow("Version", job.versionName ?: "pending")
        MetadataRow("APK size", Formatters.bytes(job.apkSize))
        MetadataRow("APK SHA-256", job.apkSha256 ?: "pending", mono = true)
        MetadataRow("Rebuild", job.rebuildStatus.replace('_', ' '))
        MetadataRow("Warnings", job.warningsCount.toString())
        MetadataRow("Errors", job.errorsCount.toString())
        MetadataRow("Attempts", job.attempts.toString())

        if (job.errorCode != null) {
            SectionHeader("Failure")
            Notice("${job.errorCode}: ${job.errorMessage.orEmpty()}", Tone.ERROR)
        }

        SectionHeader("Actions")
        Divider()
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
            SecondaryAction(text = "View log", onClick = onViewLog)
            SecondaryAction(text = "Result", onClick = onViewResult)
        }
        Spacer(Modifier.height(8.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
            SecondaryAction(
                text = "Retry",
                onClick = onRetry,
                enabled = job.status in setOf("FAILED", "PARTIAL", "CANCELLED"),
            )
            SecondaryAction(text = "Delete", onClick = onDelete)
        }
        Spacer(Modifier.height(16.dp))
        Text(
            "Reconstruction success and rebuild success are separate states: a job can finish while the " +
                "Gradle rebuild stays NOT ATTEMPTED or FAILED.",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}
