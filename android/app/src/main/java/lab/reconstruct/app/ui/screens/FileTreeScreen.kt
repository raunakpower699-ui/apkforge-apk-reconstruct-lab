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
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import lab.reconstruct.app.core.Formatters
import lab.reconstruct.app.ui.LabUiState
import lab.reconstruct.app.ui.components.Divider
import lab.reconstruct.app.ui.components.EmptyState
import lab.reconstruct.app.ui.components.LabScreen
import lab.reconstruct.app.ui.components.PrimaryAction
import lab.reconstruct.app.ui.components.SecondaryAction
import lab.reconstruct.app.ui.components.SectionHeader

@Composable
fun FileTreeScreen(
    state: LabUiState,
    onNavigate: (String) -> Unit,
    onDownload: () -> Unit,
    onBack: () -> Unit,
) {
    val path = state.treePath
    LabScreen(
        title = "Project file tree",
        subtitle = if (path.isEmpty()) "/" else "/$path",
        actions = { SecondaryAction(text = "Back", onClick = onBack) },
    ) {
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
            if (path.isNotEmpty()) {
                SecondaryAction(
                    text = "Up",
                    onClick = {
                        val parent = path.substringBeforeLast('/', "")
                        onNavigate(parent)
                    },
                )
            }
            SecondaryAction(text = "Root", onClick = { onNavigate("") })
        }
        SectionHeader("Entries", trailing = "${state.tree.size}")
        Divider()
        if (state.tree.isEmpty()) {
            EmptyState("This directory is empty or still loading.")
        }
        state.tree.forEach { entry ->
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .clickable(enabled = entry.type == "dir") { onNavigate(entry.path) }
                    .padding(vertical = 11.dp),
                horizontalArrangement = Arrangement.SpaceBetween,
            ) {
                Column(Modifier.weight(1f)) {
                    Text(
                        text = entry.name + if (entry.type == "dir") "/" else "",
                        style = MaterialTheme.typography.bodyMedium,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                    Text(
                        text = entry.type,
                        style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                Text(
                    text = if (entry.type == "dir") "—" else Formatters.bytes(entry.size),
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            Divider()
        }
        Spacer(Modifier.height(20.dp))
        PrimaryAction(text = "Download ZIP", onClick = onDownload, modifier = Modifier.fillMaxWidth())
        Spacer(Modifier.height(8.dp))
        Text(
            "Individual files are not downloaded one by one; the ZIP is the transfer unit.",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}
