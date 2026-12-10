plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}

android {
    namespace = "com.stellai.app"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.stellai.app"
        minSdk = 26
        targetSdk = 35
        versionCode = 82
        versionName = "0.54.0"

        // ONNX Runtime (wake word) ships native code; phones only need ARM.
        ndk {
            abiFilters += listOf("arm64-v8a", "armeabi-v7a")
        }
    }

    // Release signing: GitHub Actions decodes the SIGNING_KEY_BASE64 secret to a file and passes its path and
    // passwords here (see .github/workflows/build.yml). Without them, only the debug APK can be built.
    val keystore = System.getenv("SIGNING_KEYSTORE_FILE")
    signingConfigs {
        if (!keystore.isNullOrBlank()) {
            create("release") {
                storeFile = file(keystore)
                storePassword = System.getenv("SIGNING_STORE_PASSWORD")
                keyAlias = System.getenv("SIGNING_KEY_ALIAS")
                keyPassword = System.getenv("SIGNING_KEY_PASSWORD")
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            if (!keystore.isNullOrBlank()) signingConfig = signingConfigs.getByName("release")
        }
    }

    // The on-phone brain (llama-server, built by app/llama/build-llama-android.sh) is a program, not just a
    // library: it must be unpacked onto the phone at install so it can be started. Android only allows running
    // files from the app's native library folder, and only when they're stored unpacked like this.
    packaging {
        jniLibs {
            useLegacyPackaging = true
        }
    }

    // Unit tests (app/src/test) run on GitHub before every build; android.* calls in them return defaults
    testOptions {
        unitTests.isReturnDefaultValues = true
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
    }
    buildFeatures {
        compose = true
    }

    // The translations (server/i18n/*.json) and the legal pages go into the app as assets: the same files the
    // server carries, so the phone has them before it's connected. Made at build time, not kept in the repo.
    sourceSets["main"].assets.srcDir(layout.buildDirectory.dir("generated/shared-assets"))
}

val copySharedAssets by tasks.registering(Copy::class) {
    into(layout.buildDirectory.dir("generated/shared-assets"))
    from(rootProject.file("server/i18n")) { include("*.json"); into("i18n") }
    from(rootProject.file("docs")) { include("PRIVACY.md", "TERMS.md"); into("legal") }
    from(rootProject.projectDir) { include("THIRD_PARTY_NOTICES.md"); into("legal") }
}
tasks.named("preBuild") { dependsOn(copySharedAssets) }

dependencies {
    val composeBom = platform("androidx.compose:compose-bom:2024.12.01")
    implementation(composeBom)
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-core")
    // Line icons used throughout the app instead of emoji (unused ones are stripped from release builds)
    implementation("androidx.compose.material:material-icons-extended")
    implementation("androidx.activity:activity-compose:1.9.3")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.8.7")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.8.7")
    implementation("androidx.core:core-ktx:1.15.0")
    implementation("androidx.webkit:webkit:1.12.1")   // serves the built-in (offline) avatar page from the app's files
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.9.0")
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
    implementation("com.microsoft.onnxruntime:onnxruntime-android:1.20.0")
    implementation("androidx.exifinterface:exifinterface:1.3.7")
    implementation("androidx.work:work-runtime-ktx:2.9.1")
    // QR scanner for pairing: ZXing (open source, works offline, no Google Play services)
    implementation("com.journeyapps:zxing-android-embedded:4.3.0")
    implementation("com.google.zxing:core:3.5.3")

    // Unit tests, run by GitHub Actions before every build (a failure stops the release)
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.json:json:20240303")
}
