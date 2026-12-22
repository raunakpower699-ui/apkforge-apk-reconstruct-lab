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
import lab.reconstruct.app.ui.components.PrimaryAction
import lab.reconstruct.app.ui.components.SecondaryAction
import lab.reconstruct.app.ui.components.SectionHeader
import lab.reconstruct.app.ui.components.StatusPill
import lab.reconstruct.app.ui.components.Tone

@Composable
fun DownloadScreen(
    state: LabUiState,
    onChooseDestination: () -> Unit,
    onResume: () -> Unit,
    onBack: () -> Unit,
) {
    val download = state.download
    val job = state.currentJob
    LabScreen(
        title = "Download",
        subtitle = "Resumable with HTTP Range; verified against the published SHA-256.",
        actions = { SecondaryAction(text = "Back", onClick = onBack) },
    ) {
        SectionHeader("Archive")
        Divider()
        MetadataRow("ZIP size", Formatters.bytes(job?.outputZipSize))
        MetadataRow("SHA-256", job?.outputZipSha256 ?: "pending", mono = true)
        MetadataRow("Created", Formatters.timestamp(job?.outputZipCreatedAtIso()))
        MetadataRow("Job", job?.id ?: "—", mono = true)

        SectionHeader("Transfer")
        Divider()
        if (download == null) {
            Text(
                "Choose a destination, then the transfer starts. It writes straight to the location you pick.",
                style = MaterialTheme.typography.bodyMedium,
            )
            Spacer(Modifier.height(16.dp))
            PrimaryAction(text = "Choose destination", onClick = onChooseDestination, modifier = Modifier.fillMaxWidth())
            return@LabScreen
        }
        StatusPill(
            label = download.status,
            tone = when (download.status) {
                "VERIFIED" -> Tone.SUCCESS
                "CHECKSUM_FAILED" -> Tone.ERROR
                "DOWNLOADING" -> Tone.ACCENT
                else -> Tone.NEUTRAL
            },
        )
        Spacer(Modifier.height(10.dp))
        val percent = if (download.totalBytes > 0) {
            ((download.downloadedBytes * 100) / download.totalBytes).toInt()
        } else 0
        LabProgress(
            stage = "${Formatters.bytes(download.downloadedBytes)} / ${Formatters.bytes(download.totalBytes)}",
            progress = percent,
            determinate = download.totalBytes > 0,
        )
        Spacer(Modifier.height(10.dp))
        MetadataRow("File", download.fileName)
        MetadataRow("Verified", if (download.verified) "yes" else "no")
        if (download.status == "CHECKSUM_FAILED") {
            Spacer(Modifier.height(10.dp))
            Notice("Checksum failed: the file on disk does not match the server's SHA-256.", Tone.ERROR)
        }
        Spacer(Modifier.height(16.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
            SecondaryAction(text = "Resume", onClick = onResume)
            SecondaryAction(text = "New destination", onClick = onChooseDestination)
        }
        if (state.downloadError != null) {
            Spacer(Modifier.height(12.dp))
            Notice(state.downloadError, Tone.ERROR)
        }
    }
}

private fun lab.reconstruct.app.data.api.JobDto.outputZipCreatedAtIso(): String? = completedAt
