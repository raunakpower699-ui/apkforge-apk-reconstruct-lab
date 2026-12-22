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
import lab.reconstruct.app.ui.components.LabScreen
import lab.reconstruct.app.ui.components.MetadataRow
import lab.reconstruct.app.ui.components.Notice
import lab.reconstruct.app.ui.components.PrimaryAction
import lab.reconstruct.app.ui.components.SecondaryAction
import lab.reconstruct.app.ui.components.SectionHeader
import lab.reconstruct.app.ui.components.StatusPill
import lab.reconstruct.app.ui.components.Tone

@Composable
fun ResultScreen(
    state: LabUiState,
    onDownload: () -> Unit,
    onViewReport: () -> Unit,
    onViewTree: () -> Unit,
    onViewLog: () -> Unit,
    onBack: () -> Unit,
) {
    val job = state.currentJob
    val summary = state.summary
    LabScreen(
        title = "Reconstruction complete",
        subtitle = "Reconstructed Android Project — recovered from the compiled APK.",
        actions = { SecondaryAction(text = "Back", onClick = onBack) },
    ) {
        if (job == null) {
            Text("No job loaded.", style = MaterialTheme.typography.bodyMedium)
            return@LabScreen
        }
        Spacer(Modifier.height(12.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            StatusPill(
                label = job.status,
                tone = when (job.status) {
                    "COMPLETED" -> Tone.SUCCESS
                    "PARTIAL" -> Tone.ACCENT
                    else -> Tone.ERROR
                },
            )
            StatusPill(
                label = "Rebuild ${job.rebuildStatus.replace('_', ' ')}",
                tone = when (job.rebuildStatus) {
                    "SUCCESS" -> Tone.SUCCESS
                    "FAILED" -> Tone.ERROR
                    else -> Tone.NEUTRAL
                },
            )
        }

        SectionHeader("Result")
        Divider()
        MetadataRow("Package", job.packageName ?: summary?.packageName ?: "unknown")
        MetadataRow("APK", summary?.apkFilename ?: "—")
        MetadataRow("Original APK", Formatters.bytes(summary?.apkSize ?: job.apkSize))
        MetadataRow("Reconstructed project", Formatters.bytes(summary?.reconstructedSize ?: job.outputZipSize))
        MetadataRow("Recovered source files", (summary?.recoveredSourceFiles ?: 0).toString())
        MetadataRow("Resources", (summary?.recoveredResourceFiles ?: 0).toString())
        MetadataRow("Native libraries", (summary?.nativeLibraries ?: 0).toString())
        MetadataRow("Warnings", (summary?.warnings ?: job.warningsCount).toString())
        MetadataRow("ZIP SHA-256", job.outputZipSha256 ?: "pending", mono = true)

        if (job.status == "PARTIAL") {
            Spacer(Modifier.height(12.dp))
            Notice(
                "PARTIAL means some artefacts could not be recovered (for example method bodies without a " +
                    "decompiler on the server). The report lists each gap.",
                Tone.ACCENT,
            )
        }

        Spacer(Modifier.height(24.dp))
        PrimaryAction(
            text = "Download ZIP",
            onClick = onDownload,
            enabled = summary?.downloadAvailable ?: (job.outputZipSize != null),
            modifier = Modifier.fillMaxWidth(),
        )
        Spacer(Modifier.height(8.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
            SecondaryAction(text = "Report", onClick = onViewReport, modifier = Modifier.weight(1f))
            SecondaryAction(text = "File tree", onClick = onViewTree, modifier = Modifier.weight(1f))
            SecondaryAction(text = "Log", onClick = onViewLog, modifier = Modifier.weight(1f))
        }
        Spacer(Modifier.height(16.dp))
        Text(
            "This is not the original developer source. Byte-for-byte identity is not guaranteed.",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}
