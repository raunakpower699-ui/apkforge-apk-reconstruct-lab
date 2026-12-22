"""Dependency hints recovered from class descriptors and string constants.

An APK carries no build file, so the only honest signal is which third-party
packages the bytecode actually references. Each hint is labelled ``detected`` --
never presented as a resolved, versioned dependency.
"""
from __future__ import annotations

from .dex import DexFile

KNOWN = [
    ("okhttp3.", "com.squareup.okhttp3:okhttp", "OkHttp"),
    ("okio.", "com.squareup.okio:okio", "Okio"),
    ("retrofit2.", "com.squareup.retrofit2:retrofit", "Retrofit"),
    ("com.google.gson.", "com.google.code.gson:gson", "Gson"),
    ("com.squareup.moshi.", "com.squareup.moshi:moshi", "Moshi"),
    ("com.fasterxml.jackson.", "com.fasterxml.jackson.core:jackson-databind", "Jackson"),
    ("androidx.", "androidx.*:androidx", "AndroidX"),
    ("com.google.android.material.", "com.google.android.material:material", "Material Components"),
    ("com.google.firebase.", "com.google.firebase:firebase-*", "Firebase"),
    ("com.google.android.gms.", "com.google.android.gms:play-services-*", "Google Play services"),
    ("io.reactivex.", "io.reactivex.rxjava2:rxjava", "RxJava 2"),
    ("rx.", "io.reactivex.rxjava1:rxjava", "RxJava 1"),
    ("dagger.", "com.google.dagger:dagger", "Dagger"),
    ("javax.inject.", "javax.inject:javax.inject", "JSR-330"),
    ("kotlin.", "org.jetbrains.kotlin:kotlin-stdlib", "Kotlin stdlib"),
    ("kotlinx.coroutines.", "org.jetbrains.kotlinx:kotlinx-coroutines-core", "Kotlin coroutines"),
    ("kotlinx.serialization.", "org.jetbrains.kotlinx:kotlinx-serialization-json", "kotlinx.serialization"),
    ("com.bumptech.glide.", "com.github.bumptech.glide:glide", "Glide"),
    ("com.squareup.picasso.", "com.squareup.picasso:picasso", "Picasso"),
    ("coil.", "io.coil-kt:coil", "Coil"),
    ("io.realm.", "io.realm:realm-android", "Realm"),
    ("org.greenrobot.greendao", "org.greenrobot:greendao", "greenDAO"),
    ("net.sqlcipher.", "net.zetetic:android-database-sqlcipher", "SQLCipher"),
    ("org.apache.http.", "org.apache.httpcomponents:httpclient-android", "Apache HttpClient"),
    ("org.json.", "org.json:json", "org.json"),
    ("com.facebook.", "com.facebook.android:facebook-android-sdk", "Facebook SDK"),
    ("com.appsflyer.", "com.appsflyer:af-android-sdk", "AppsFlyer"),
    ("com.adjust.sdk.", "com.adjust.sdk:adjust-android", "Adjust"),
    ("com.amplitude.", "com.amplitude:android-sdk", "Amplitude"),
    ("com.mixpanel.", "com.mixpanel.android:mixpanel-android", "Mixpanel"),
    ("com.onesignal.", "com.onesignal:OneSignal", "OneSignal"),
    ("com.crashlytics.", "com.crashlytics.sdk.android:crashlytics", "Crashlytics"),
    ("io.fabric.", "io.fabric.sdk.android:fabric", "Fabric"),
    ("io.flutter.", "io.flutter:flutter_embedding", "Flutter embedding"),
    ("com.facebook.react.", "com.facebook.react:react-native", "React Native"),
    ("org.apache.cordova.", "org.apache.cordova:framework", "Cordova"),
    ("com.unity3d.player.", "com.unity3d.player:unity-classes", "Unity runtime"),
    ("io.sentry.", "io.sentry:sentry-android", "Sentry"),
    ("com.google.protobuf.", "com.google.protobuf:protobuf-javalite", "Protocol Buffers"),
    ("io.grpc.", "io.grpc:grpc-okhttp", "gRPC"),
    ("org.jsoup.", "org.jsoup:jsoup", "jsoup"),
    ("com.google.zxing.", "com.google.zxing:core", "ZXing"),
    ("org.bouncycastle.", "org.bouncycastle:bcprov-jdk15on", "Bouncy Castle"),
    ("net.openid.appauth", "net.openid:appauth", "AppAuth"),
    ("com.google.accompanist.", "com.google.accompanist:accompanist-*", "Accompanist"),
    ("androidx.compose.", "androidx.compose.*:compose", "Jetpack Compose"),
    ("com.airbnb.lottie.", "com.airbnb.android:lottie", "Lottie"),
    ("org.tensorflow.lite.", "org.tensorflow:tensorflow-lite", "TensorFlow Lite"),
    ("com.google.mlkit.", "com.google.mlkit:*", "ML Kit"),
    ("com.mapbox.", "com.mapbox.mapboxsdk:mapbox-android-sdk", "Mapbox"),
    ("com.google.android.gms.maps", "com.google.android.gms:play-services-maps", "Google Maps"),
]

STRING_MARKERS = {
    "okhttp/": "OkHttp user agent string",
    "Retrofit": "Retrofit marker",
    "firebase": "Firebase configuration string",
    "Flutter": "Flutter runtime marker",
    "ReactNative": "React Native marker",
    "UnityPlayer": "Unity runtime marker",
    "gson": "Gson marker",
    "kotlin.Metadata": "Kotlin metadata",
}


def detect_dependencies(dex_files: list[DexFile], extra_strings: list[str] | None = None) -> list[dict]:
    seen: dict[str, dict] = {}
    for dex in dex_files:
        for cls in dex.classes:
            binary = cls.binary_name
            for prefix, coord, label in KNOWN:
                if binary.startswith(prefix):
                    entry = seen.setdefault(
                        coord,
                        {
                            "name": label,
                            "coordinate": coord,
                            "status": "detected",
                            "evidence": [],
                            "note": "Referenced by bytecode; version not recoverable from the APK.",
                        },
                    )
                    if len(entry["evidence"]) < 5 and binary not in entry["evidence"]:
                        entry["evidence"].append(binary)
    if extra_strings:
        blob = "\n".join(extra_strings[:20000])
        for marker, label in STRING_MARKERS.items():
            if marker in blob:
                coord = f"unknown:{marker}"
                seen.setdefault(
                    coord,
                    {
                        "name": label,
                        "coordinate": coord,
                        "status": "detected",
                        "evidence": [f'string constant "{marker}"'],
                        "note": "String constant match only; no Maven coordinate recovered.",
                    },
                )
    return sorted(seen.values(), key=lambda d: d["name"].lower())
