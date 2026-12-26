import java.net.URI
import java.nio.file.Files
import java.nio.file.StandardCopyOption
import java.security.MessageDigest
import java.util.Properties
import org.gradle.jvm.toolchain.JavaLanguageVersion

plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.compose)
    alias(libs.plugins.kotlin.serialization)
    alias(libs.plugins.screenshot)
}

// The phone's version has one source: phone/phone.version, one line <major>.<minor>.<patch>. -PphoneVersionName and the
// release workflow's UTUBOT_VERSION_NAME name one build differently; a text that is not three numbers stops the build.
val versionCodeMajorStep = 10_000
val versionCodeMinorStep = 100
val phoneVersionFile = rootDir.resolve("phone.version")
if (!phoneVersionFile.isFile) {
    error("the phone version file ${phoneVersionFile.path} is missing; it holds one line <major>.<minor>.<patch>")
}
val phoneVersionName =
    System.getenv("UTUBOT_VERSION_NAME")?.trim()?.takeIf { it.isNotEmpty() }
        ?: providers.gradleProperty("phoneVersionName").orNull?.trim()?.takeIf { it.isNotEmpty() }
        ?: phoneVersionFile.readText().trim()
val phoneVersionParts = Regex("""^(\d+)\.(\d+)\.(\d+)""").find(phoneVersionName)
    ?: error("the phone version '$phoneVersionName' must be <major>.<minor>.<patch>; ${phoneVersionFile.path} holds one such line")
val phoneVersionCode =
    phoneVersionParts.groupValues[1].toInt() * versionCodeMajorStep +
        phoneVersionParts.groupValues[2].toInt() * versionCodeMinorStep +
        phoneVersionParts.groupValues[3].toInt()

// The release key: the phone's four names (UTUBOT_PHONE_KEYSTORE, UTUBOT_PHONE_KEYSTORE_PASSWORD, UTUBOT_PHONE_KEY_ALIAS
// and UTUBOT_PHONE_KEY_PASSWORD) from the environment, else the same four in a gitignored phone/keystore.properties. The
// TV's names are read as well, so a release built by utubot-release.yml, which carries the one key of both apps, stays
// signed. With all four the release type is signed; without them assembleRelease passes and gives an unsigned APK.
val repoRoot = rootDir.parentFile

fun loadKeystoreProperties(file: File): Properties =
    Properties().apply { if (file.isFile) file.inputStream().use { stream -> load(stream) } }

val phoneKeystoreProperties = loadKeystoreProperties(rootDir.resolve("keystore.properties"))
val repoKeystoreProperties = loadKeystoreProperties(repoRoot.resolve("keystore.properties"))

fun firstSecret(phoneEnv: String, tvEnv: String, tvProp: String): String? =
    listOf(
        System.getenv(phoneEnv), phoneKeystoreProperties.getProperty(phoneEnv),
        System.getenv(tvEnv), repoKeystoreProperties.getProperty(tvProp),
    ).firstOrNull { !it.isNullOrBlank() }

val phoneKeystore = firstSecret("UTUBOT_PHONE_KEYSTORE", "UTUBOT_KEYSTORE", "storeFile")?.let { repoRoot.resolve(it).path }
val phoneStorePassword = firstSecret("UTUBOT_PHONE_KEYSTORE_PASSWORD", "UTUBOT_KEYSTORE_PASSWORD", "storePassword")
val phoneKeyAlias = firstSecret("UTUBOT_PHONE_KEY_ALIAS", "UTUBOT_KEY_ALIAS", "keyAlias")
val phoneKeyPassword = firstSecret("UTUBOT_PHONE_KEY_PASSWORD", "UTUBOT_KEY_PASSWORD", "keyPassword")
val releaseSigned = listOf(phoneKeystore, phoneStorePassword, phoneKeyAlias, phoneKeyPassword).none { it.isNullOrBlank() }

android {
    namespace = "dev.utubot.phone"
    compileSdk = 37

    defaultConfig {
        applicationId = "dev.utubot.phone"
        minSdk = 26
        targetSdk = 37
        versionCode = phoneVersionCode
        versionName = phoneVersionName
        ndk { abiFilters += "arm64-v8a" }
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
    }

    signingConfigs {
        if (releaseSigned) {
            create("release") {
                storeFile = file(phoneKeystore!!)
                storePassword = phoneStorePassword
                keyAlias = phoneKeyAlias
                keyPassword = phoneKeyPassword
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            isDebuggable = false
            if (releaseSigned) {
                signingConfig = signingConfigs.getByName("release")
            }
        }
    }

    packaging {
        // Stored compressed in the APK (the ONNX Runtime library is 36 MB); the system unpacks it at install time.
        jniLibs { useLegacyPackaging = true }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    buildFeatures {
        compose = true
        buildConfig = true
    }

    experimentalProperties["android.experimental.enableScreenshotTest"] = true
}

// Gradle compiles with the JVM that runs the build unless the module names a toolchain, and on a runner whose PATH carries
// only a JRE that JVM has no javac: every compile task then fails with "does not provide the required capabilities:
// [JAVA_COMPILER]". JDK 17 is the level this module compiles to and the one the CI phone job sets up, so naming it lets
// Gradle take a real JDK from the installations it detects instead of the JRE in front of it.
java {
    toolchain {
        languageVersion = JavaLanguageVersion.of(17)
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
    implementation(libs.androidx.work.runtime)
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
    screenshotTestImplementation(libs.androidx.ui.tooling)
    screenshotTestImplementation(libs.androidx.ui.tooling.preview)
    screenshotTestImplementation(libs.screenshot.validation.api)
}

/**
 * Downloads the openWakeWord models listed in `wakeword/models.lock.json` by their pinned URL, checks each sha256 and
 * copies them into a generated assets folder. The models are CC-BY-NC-SA or of unconfirmed licence, so they are never
 * committed: the download cache lives in the Gradle user home (outside the repository), or in `-PwakewordCache=DIR`.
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
                download(model["url"] as String, partial, file)
                val actual = sha256(partial)
                if (actual != sha) {
                    partial.delete()
                    throw GradleException("$file: sha256 $actual does not match the pinned $sha")
                }
                Files.move(partial.toPath(), cached.toPath(), StandardCopyOption.REPLACE_EXISTING)
            }
            cached.copyTo(target.resolve(file), overwrite = true)
        }
    }

    /** Three tries with a growing wait; a download that keeps failing stops the build with the last error. */
    private fun download(url: String, target: File, name: String) {
        var wait = RETRY_WAIT_MS
        for (attempt in 1..ATTEMPTS) {
            try {
                logger.lifecycle("Downloading $name (try $attempt of $ATTEMPTS)")
                val connection = URI(url).toURL().openConnection()
                connection.connectTimeout = TIMEOUT_MS
                connection.readTimeout = TIMEOUT_MS
                connection.getInputStream().use { input -> target.outputStream().use { input.copyTo(it) } }
                return
            } catch (e: java.io.IOException) {
                target.delete()
                if (attempt == ATTEMPTS) throw GradleException("$name: download failed after $ATTEMPTS tries: ${e.message}", e)
                Thread.sleep(wait)
                wait *= 2
            }
        }
    }

    private fun sha256(file: File): String =
        MessageDigest.getInstance("SHA-256").digest(file.readBytes()).joinToString("") { "%02x".format(it) }

    private companion object {
        const val TIMEOUT_MS = 30_000
        const val ATTEMPTS = 3
        const val RETRY_WAIT_MS = 2_000L
    }
}

val fetchWakewordModels = tasks.register<FetchWakewordModels>("fetchWakewordModels") {
    lockFile.set(rootProject.layout.projectDirectory.file("wakeword/models.lock.json"))
    cacheDir.set(
        providers.gradleProperty("wakewordCache").map { layout.projectDirectory.dir(it) }
            .orElse(layout.dir(providers.provider { gradle.gradleUserHomeDir.resolve("wakeword-cache") })),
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

tasks.register("screenshotUpdate") {
    group = "verification"
    description = "Writes the phone screenshot reference pictures."
    dependsOn("updateDebugScreenshotTest")
}

tasks.register("screenshotCheck") {
    group = "verification"
    description = "Fails when a phone screen differs from its reference picture."
    dependsOn("validateDebugScreenshotTest")
}
