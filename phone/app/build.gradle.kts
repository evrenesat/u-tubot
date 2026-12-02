import java.net.URI
import java.security.MessageDigest

plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.compose)
    alias(libs.plugins.kotlin.serialization)
}

android {
    namespace = "dev.utubot.phone"
    compileSdk = 37

    defaultConfig {
        applicationId = "dev.utubot.phone"
        minSdk = 26
        targetSdk = 37
        versionCode = 8
        versionName = "0.3.5"
        ndk { abiFilters += "arm64-v8a" }
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
    }

    buildTypes {
        release {
            isMinifyEnabled = false
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    buildFeatures {
        compose = true
    }

}

dependencies {
    implementation(libs.androidx.core.ktx)
    implementation(libs.androidx.lifecycle.runtime.ktx)
    implementation(libs.androidx.lifecycle.viewmodel.compose)
    implementation(libs.androidx.activity.compose)
    implementation(libs.androidx.appcompat)
    implementation(libs.androidx.webkit)

    implementation(platform(libs.androidx.compose.bom))
    implementation(libs.androidx.ui)
    implementation(libs.androidx.ui.tooling.preview)
    implementation(libs.androidx.material3)
    implementation(libs.androidx.material.icons)
    debugImplementation(libs.androidx.ui.tooling.preview)

    implementation(libs.androidx.datastore.preferences)
    implementation(libs.onnxruntime.android)
    implementation(libs.okhttp)
    implementation(libs.zxing.core)
    implementation(libs.swiperefreshlayout)
    implementation(libs.kotlinx.serialization.json)
    implementation(libs.kotlinx.coroutines.core)
    implementation(libs.kotlinx.coroutines.android)

    testImplementation(libs.onnxruntime.jvm)
    testImplementation(libs.junit)
    testImplementation(libs.okhttp.mockwebserver)
    testImplementation(libs.kotlinx.coroutines.test)
}

/**
 * Downloads the openWakeWord models listed in `wakeword/models.lock.json` by their pinned URL, checks each sha256 and
 * copies them into a generated assets folder. The models are CC-BY-NC-SA or of unconfirmed licence, so they are never
 * committed: the download cache lives in the build directory (gitignored), or in `-PwakewordCache=DIR` to share it.
 */
abstract class FetchWakewordModels : DefaultTask() {
    @get:InputFile
    @get:PathSensitive(PathSensitivity.NONE)
    abstract val lockFile: RegularFileProperty

    @get:Internal
    abstract val cacheDir: DirectoryProperty

    @get:OutputDirectory
    abstract val outputDir: DirectoryProperty

    @TaskAction
    fun fetch() {
        @Suppress("UNCHECKED_CAST")
        val lock = groovy.json.JsonSlurper().parse(lockFile.get().asFile) as Map<String, Any>
        @Suppress("UNCHECKED_CAST")
        val models = lock["models"] as List<Map<String, Any>>
        val target = outputDir.get().asFile.resolve("wakeword").apply { deleteRecursively(); mkdirs() }
        val cache = cacheDir.get().asFile.apply { mkdirs() }
        for (model in models) {
            val file = model["file"] as String
            val sha = model["sha256"] as String
            val cached = cache.resolve("$sha-$file")
            if (!cached.isFile || sha256(cached) != sha) {
                val partial = cache.resolve("$sha-$file.part")
                logger.lifecycle("Downloading $file")
                val connection = URI(model["url"] as String).toURL().openConnection()
                connection.connectTimeout = TIMEOUT_MS
                connection.readTimeout = TIMEOUT_MS
                connection.getInputStream().use { input -> partial.outputStream().use { input.copyTo(it) } }
                val actual = sha256(partial)
                if (actual != sha) {
                    partial.delete()
                    throw GradleException("$file: sha256 $actual does not match the pinned $sha")
                }
                partial.renameTo(cached)
            }
            cached.copyTo(target.resolve(file), overwrite = true)
        }
    }

    private fun sha256(file: File): String =
        MessageDigest.getInstance("SHA-256").digest(file.readBytes()).joinToString("") { "%02x".format(it) }

    private companion object {
        const val TIMEOUT_MS = 30_000
    }
}

val fetchWakewordModels = tasks.register<FetchWakewordModels>("fetchWakewordModels") {
    lockFile.set(rootProject.layout.projectDirectory.file("wakeword/models.lock.json"))
    cacheDir.set(
        providers.gradleProperty("wakewordCache").map { layout.projectDirectory.dir(it) }
            .orElse(layout.buildDirectory.dir("wakeword-cache")),
    )
    outputDir.set(layout.buildDirectory.dir("generated/wakeword-assets"))
}

androidComponents {
    onVariants { variant ->
        variant.sources.assets?.addGeneratedSourceDirectory(fetchWakewordModels, FetchWakewordModels::outputDir)
    }
}

tasks.withType<Test>().configureEach {
    dependsOn(fetchWakewordModels)
    systemProperty("wakeword.models", fetchWakewordModels.flatMap { it.outputDir }.get().asFile.resolve("wakeword").path)
    systemProperty("wakeword.meta", layout.projectDirectory.dir("src/main/assets/wakeword").asFile.path)
}

// Unit tests run on the desktop JVM: they use the JVM build of onnxruntime, not the Android archive.
configurations.matching { it.name.endsWith("UnitTestRuntimeClasspath") }.configureEach {
    exclude(group = "com.microsoft.onnxruntime", module = "onnxruntime-android")
}
