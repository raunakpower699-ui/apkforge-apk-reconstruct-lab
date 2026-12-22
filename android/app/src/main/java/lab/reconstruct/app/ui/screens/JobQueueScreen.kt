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
import lab.reconstruct.app.ui.components.SecondaryAction
import lab.reconstruct.app.ui.components.SectionHeader
import lab.reconstruct.app.ui.components.StatusPill
import lab.reconstruct.app.ui.components.Tone

@Composable
fun JobQueueScreen(
    state: LabUiState,
    onRefresh: () -> Unit,
    onOpenJob: (String) -> Unit,
) {
    LabScreen(
        title = "Jobs",
        subtitle = "Server-side processing jobs and their live stage.",
        actions = { SecondaryAction(text = "Refresh", onClick = onRefresh) },
    ) {
        if (state.jobs.isEmpty()) {
            EmptyState("No jobs yet. Upload an APK to create one.")
            return@LabScreen
        }
        SectionHeader("Queue", trailing = "${state.jobs.size} jobs")
        state.jobs.forEach { job ->
            Column(
                Modifier
                    .fillMaxWidth()
                    .clickable { onOpenJob(job.id) }
                    .padding(vertical = 12.dp),
            ) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                ) {
                    Text(
                        job.packageName ?: "unknown package",
                        style = MaterialTheme.typography.titleMedium,
                    )
                    StatusPill(
                        label = job.status,
                        tone = when (job.status) {
                            "COMPLETED" -> Tone.SUCCESS
                            "PARTIAL" -> Tone.ACCENT
                            "FAILED" -> Tone.ERROR
                            else -> Tone.ACCENT
                        },
                    )
                }
                Spacer(Modifier.height(4.dp))
                Text(
                    "${job.stage} · ${job.versionName ?: "version unknown"} · " +
                        Formatters.timestamp(job.createdAt),
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Spacer(Modifier.height(8.dp))
                LabProgress(job.stage, job.progress, job.progressDeterminate)
            }
            Divider()
        }
    }
}
