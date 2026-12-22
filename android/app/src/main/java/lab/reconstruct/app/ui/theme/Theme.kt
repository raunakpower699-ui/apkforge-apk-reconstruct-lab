package lab.reconstruct.app.ui.theme

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp

// Developer-tool palette: charcoal surfaces, warm off-white type, one amber accent,
// restrained success/error states. No gradients, no rainbow status colours.
val Charcoal = Color(0xFF17171A)
val CharcoalElevated = Color(0xFF1F1F23)
val CharcoalDivider = Color(0xFF2C2C31)
val WarmOffWhite = Color(0xFFF4EFE7)
val WarmMuted = Color(0xFFA8A29A)
val MutedAmber = Color(0xFFC8791F)
val MutedAmberDim = Color(0xFF7A4A12)
val SuccessGreen = Color(0xFF3F7F5B)
val ErrorRed = Color(0xFFB03A2E)

private val DarkScheme = darkColorScheme(
    primary = MutedAmber,
    onPrimary = Charcoal,
    primaryContainer = MutedAmberDim,
    onPrimaryContainer = WarmOffWhite,
    secondary = WarmMuted,
    onSecondary = Charcoal,
    background = Charcoal,
    onBackground = WarmOffWhite,
    surface = CharcoalElevated,
    onSurface = WarmOffWhite,
    surfaceVariant = CharcoalDivider,
    onSurfaceVariant = WarmMuted,
    outline = CharcoalDivider,
    error = ErrorRed,
    onError = WarmOffWhite,
)

private val LightScheme = lightColorScheme(
    primary = MutedAmberDim,
    onPrimary = WarmOffWhite,
    background = WarmOffWhite,
    onBackground = Charcoal,
    surface = Color(0xFFFBF7F0),
    onSurface = Charcoal,
    surfaceVariant = Color(0xFFE7DFD2),
    onSurfaceVariant = Color(0xFF5A554E),
    outline = Color(0xFFCFC5B4),
    error = ErrorRed,
)

private val Mono = FontFamily.Monospace

private val LabTypography = Typography(
    displaySmall = TextStyle(fontFamily = FontFamily.Default, fontWeight = FontWeight.SemiBold, fontSize = 30.sp, lineHeight = 36.sp, letterSpacing = (-0.4).sp),
    headlineMedium = TextStyle(fontFamily = FontFamily.Default, fontWeight = FontWeight.SemiBold, fontSize = 22.sp, lineHeight = 28.sp),
    titleLarge = TextStyle(fontFamily = FontFamily.Default, fontWeight = FontWeight.SemiBold, fontSize = 18.sp, lineHeight = 24.sp),
    titleMedium = TextStyle(fontFamily = FontFamily.Default, fontWeight = FontWeight.Medium, fontSize = 15.sp, lineHeight = 20.sp),
    bodyLarge = TextStyle(fontFamily = FontFamily.Default, fontSize = 15.sp, lineHeight = 22.sp),
    bodyMedium = TextStyle(fontFamily = FontFamily.Default, fontSize = 13.5.sp, lineHeight = 19.sp),
    bodySmall = TextStyle(fontFamily = FontFamily.Default, fontSize = 12.sp, lineHeight = 16.sp),
    labelLarge = TextStyle(fontFamily = FontFamily.Default, fontWeight = FontWeight.Medium, fontSize = 13.sp, letterSpacing = 0.6.sp),
    labelSmall = TextStyle(fontFamily = Mono, fontSize = 11.sp, letterSpacing = 0.4.sp),
)

@Composable
fun LabTheme(darkTheme: Boolean = isSystemInDarkTheme(), content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = if (darkTheme) DarkScheme else LightScheme,
        typography = LabTypography,
        content = content,
    )
}
