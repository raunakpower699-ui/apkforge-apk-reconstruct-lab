# Gson models are reflected on; keep their field names.
-keepclassmembers class lab.reconstruct.app.data.api.** { <fields>; }
-keepattributes Signature, *Annotation*, InnerClasses, EnclosingMethod

# Retrofit / OkHttp
-dontwarn okhttp3.**
-dontwarn retrofit2.**
-keepclasseswithmembers class * { @retrofit2.http.* <methods>; }

# Room
-keep class * extends androidx.room.RoomDatabase
