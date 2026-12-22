package lab.reconstruct.app.ui

import android.content.Intent
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Description
import androidx.compose.material.icons.outlined.Folder
import androidx.compose.material.icons.outlined.Home
import androidx.compose.material.icons.outlined.Settings
import androidx.compose.material.icons.outlined.Upload
import androidx.compose.material3.Icon
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.navigation.NavHostController
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.currentBackStackEntryAsState
import androidx.navigation.compose.rememberNavController
import lab.reconstruct.app.data.auth.SessionState
import lab.reconstruct.app.ui.screens.ApkDetailsScreen
import lab.reconstruct.app.ui.screens.DownloadScreen
import lab.reconstruct.app.ui.screens.FileTreeScreen
import lab.reconstruct.app.ui.screens.HistoryScreen
import lab.reconstruct.app.ui.screens.HomeScreen
import lab.reconstruct.app.ui.screens.JobDetailsScreen
import lab.reconstruct.app.ui.screens.JobQueueScreen
import lab.reconstruct.app.ui.screens.LiveLogScreen
import lab.reconstruct.app.ui.screens.ResultScreen
import lab.reconstruct.app.ui.screens.SettingsScreen
import lab.reconstruct.app.ui.screens.SignInScreen
import lab.reconstruct.app.ui.screens.UploadDetailsScreen
import lab.reconstruct.app.ui.screens.UploadScreen

object Routes {
    const val HOME = "home"
    const val APK = "apk"
    const val UPLOADS = "uploads"
    const val UPLOAD_DETAILS = "upload/{id}"
    const val JOBS = "jobs"
    const val JOB_DETAILS = "job/{id}"
    const val LOG = "log/{id}"
    const val RESULT = "result/{id}"
    const val TREE = "tree/{id}"
    const val DOWNLOAD = "download/{id}"
    const val PROJECTS = "projects"
    const val SETTINGS = "settings"

    fun upload(id: String) = "upload/$id"
    fun job(id: String) = "job/$id"
    fun log(id: String) = "log/$id"
    fun result(id: String) = "result/$id"
    fun tree(id: String) = "tree/$id"
    fun download(id: String) = "download/$id"
}

private data class Tab(val route: String, val label: String, val icon: androidx.compose.ui.graphics.vector.ImageVector)

private val tabs = listOf(
    Tab(Routes.HOME, "Home", Icons.Outlined.Home),
    Tab(Routes.UPLOADS, "Uploads", Icons.Outlined.Upload),
    Tab(Routes.JOBS, "Jobs", Icons.Outlined.Description),
    Tab(Routes.PROJECTS, "Projects", Icons.Outlined.Folder),
    Tab(Routes.SETTINGS, "Settings", Icons.Outlined.Settings),
)

@Composable
fun LabApp(viewModel: LabViewModel) {
    val state by viewModel.state.collectAsStateWithLifecycle()
    val navController = rememberNavController()
    val snackbar = remember { SnackbarHostState() }
    val context = LocalContext.current

    val pickApk = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) {
            runCatching {
                context.contentResolver.takePersistableUriPermission(
                    uri, Intent.FLAG_GRANT_READ_URI_PERMISSION
                )
            }
            viewModel.selectApk(uri)
            navController.navigate(Routes.APK)
        }
    }

    var pendingDownloadJob by remember { mutableStateOf<String?>(null) }
    val createZip = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("application/zip")) { uri ->
        val jobId = pendingDownloadJob
        if (uri != null && jobId != null) {
            viewModel.startDownload(jobId, uri)
            navController.navigate(Routes.download(jobId))
        }
        pendingDownloadJob = null
    }

    LaunchedEffect(state.message) {
        val message = state.message
        if (message != null) {
            snackbar.showSnackbar(message)
            viewModel.clearMessage()
        }
    }

    if (state.session is SessionState.SignedOut) {
        Scaffold(snackbarHost = { SnackbarHost(snackbar) }) { _ ->
            SignInScreen(
                state = state,
                onSubmit = { email, password, register ->
                    viewModel.signIn(email, password, register)
                },
            )
        }
        return
    }

    val backStack by navController.currentBackStackEntryAsState()
    val currentRoute = backStack?.destination?.route
    val showBar = tabs.any { it.route == currentRoute }

    Scaffold(
        snackbarHost = { SnackbarHost(snackbar) },
        bottomBar = {
            if (showBar) {
                NavigationBar {
                    tabs.forEach { tab ->
                        NavigationBarItem(
                            selected = currentRoute == tab.route,
                            onClick = {
                                if (currentRoute != tab.route) {
                                    navController.navigate(tab.route) {
                                        popUpTo(Routes.HOME) { saveState = true }
                                        launchSingleTop = true
                                        restoreState = true
                                    }
                                }
                            },
                            icon = { Icon(tab.icon, contentDescription = tab.label) },
                            label = { Text(tab.label) },
                        )
                    }
                }
            }
        },
    ) { padding ->
        NavHost(
            navController = navController,
            startDestination = Routes.HOME,
            modifier = Modifier.padding(padding),
        ) {
            composable(Routes.HOME) {
                LaunchedEffect(Unit) { viewModel.refreshSystemStatus() }
                HomeScreen(
                    state = state,
                    onSelectApk = { pickApk.launch(arrayOf("*/*")) },
                    onOpenUploads = { navController.navigate(Routes.UPLOADS) },
                    onOpenJobs = {
                        viewModel.refreshJobs()
                        navController.navigate(Routes.JOBS)
                    },
                    onOpenProjects = {
                        viewModel.refreshJobs()
                        navController.navigate(Routes.PROJECTS)
                    },
                    onRefresh = { viewModel.refreshSystemStatus() },
                )
            }
            composable(Routes.APK) {
                ApkDetailsScreen(
                    state = state,
                    onPickAgain = { pickApk.launch(arrayOf("*/*")) },
                    onStartUpload = {
                        viewModel.startUpload { navController.navigate(Routes.UPLOADS) }
                    },
                    onBack = { navController.popBackStack() },
                )
            }
            composable(Routes.UPLOADS) {
                LaunchedEffect(Unit) { viewModel.refreshJobs() }
                UploadScreen(
                    state = state,
                    onSelectApk = { pickApk.launch(arrayOf("*/*")) },
                    onOpenUpload = { id -> navController.navigate(Routes.upload(id)) },
                    onResume = viewModel::resumeUpload,
                    onPause = viewModel::pauseUpload,
                )
            }
            composable(Routes.UPLOAD_DETAILS) { entry ->
                val id = entry.arguments?.getString("id").orEmpty()
                LaunchedEffect(id) { viewModel.syncUpload(id) }
                UploadDetailsScreen(
                    state = state,
                    uploadId = id,
                    onBack = { navController.popBackStack() },
                    onResume = viewModel::resumeUpload,
                    onPause = viewModel::pauseUpload,
                    onSync = viewModel::syncUpload,
                    onDelete = { uploadId ->
                        viewModel.deleteUpload(uploadId)
                        navController.popBackStack()
                    },
                )
            }
            composable(Routes.JOBS) {
                LaunchedEffect(Unit) { viewModel.refreshJobs() }
                JobQueueScreen(
                    state = state,
                    onRefresh = viewModel::refreshJobs,
                    onOpenJob = { id ->
                        viewModel.openJob(id)
                        navController.navigate(Routes.job(id))
                    },
                )
            }
            composable(Routes.JOB_DETAILS) { entry ->
                val id = entry.arguments?.getString("id").orEmpty()
                LaunchedEffect(id) { viewModel.openJob(id) }
                JobDetailsScreen(
                    state = state,
                    jobId = id,
                    onBack = { navController.popBackStack() },
                    onViewLog = { navController.navigate(Routes.log(id)) },
                    onViewResult = { navController.navigate(Routes.result(id)) },
                    onRetry = { viewModel.retryJob(id) },
                    onDelete = {
                        viewModel.deleteJob(id)
                        navController.popBackStack()
                    },
                )
            }
            composable(Routes.LOG) {
                LiveLogScreen(state = state, onBack = { navController.popBackStack() })
            }
            composable(Routes.RESULT) { entry ->
                val id = entry.arguments?.getString("id").orEmpty()
                LaunchedEffect(id) { viewModel.openJob(id) }
                ResultScreen(
                    state = state,
                    onDownload = {
                        pendingDownloadJob = id
                        createZip.launch("reconstructed-project.zip")
                    },
                    onViewReport = { navController.navigate(Routes.log(id)) },
                    onViewTree = {
                        viewModel.openTree(id, "")
                        navController.navigate(Routes.tree(id))
                    },
                    onViewLog = { navController.navigate(Routes.log(id)) },
                    onBack = { navController.popBackStack() },
                )
            }
            composable(Routes.TREE) { entry ->
                val id = entry.arguments?.getString("id").orEmpty()
                LaunchedEffect(id) { viewModel.openTree(id, "") }
                FileTreeScreen(
                    state = state,
                    onNavigate = { path -> viewModel.openTree(id, path) },
                    onDownload = {
                        pendingDownloadJob = id
                        createZip.launch("reconstructed-project.zip")
                    },
                    onBack = { navController.popBackStack() },
                )
            }
            composable(Routes.DOWNLOAD) { entry ->
                val id = entry.arguments?.getString("id").orEmpty()
                LaunchedEffect(id) {
                    viewModel.openJob(id)
                    viewModel.observeDownload(id)
                }
                DownloadScreen(
                    state = state,
                    onChooseDestination = {
                        pendingDownloadJob = id
                        createZip.launch("reconstructed-project.zip")
                    },
                    onResume = {
                        pendingDownloadJob = id
                        createZip.launch("reconstructed-project.zip")
                    },
                    onBack = { navController.popBackStack() },
                )
            }
            composable(Routes.PROJECTS) {
                LaunchedEffect(Unit) { viewModel.refreshJobs() }
                HistoryScreen(
                    state = state,
                    onRefresh = viewModel::refreshJobs,
                    onOpenJob = { id ->
                        viewModel.openJob(id)
                        navController.navigate(Routes.result(id))
                    },
                    onDelete = viewModel::deleteJob,
                )
            }
            composable(Routes.SETTINGS) {
                SettingsScreen(
                    state = state,
                    onSaveUrl = { url ->
                        viewModel.setBaseUrl(url)
                        viewModel.probeConnection()
                    },
                    onProbe = viewModel::probeConnection,
                    onChunkSize = viewModel::setChunkSize,
                    onWifiOnly = viewModel::setWifiOnly,
                    onSignOut = viewModel::signOut,
                )
            }
        }
    }
}
