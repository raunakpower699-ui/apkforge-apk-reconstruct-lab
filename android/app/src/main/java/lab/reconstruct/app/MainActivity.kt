package lab.reconstruct.app

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.lifecycle.viewmodel.compose.viewModel
import lab.reconstruct.app.ui.LabApp
import lab.reconstruct.app.ui.LabViewModel
import lab.reconstruct.app.ui.theme.LabTheme

class MainActivity : ComponentActivity() {

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            LabTheme {
                val viewModel: LabViewModel = viewModel()
                LabApp(viewModel)
            }
        }
    }
}
