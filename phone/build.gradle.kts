plugins {
    alias(libs.plugins.android.application) apply false
    alias(libs.plugins.kotlin.compose) apply false
    alias(libs.plugins.kotlin.serialization) apply false
    alias(libs.plugins.screenshot) apply false
}

// The phone's version, the same rule as the TV build (smarttubetv/build.gradle): versionName is <series>.<patch>, the
// series (major.minor) from utubot.version at the repository root and the patch the release workflow passes as
// UTUBOT_VERSION_NAME (or -PutubotVersionName); versionCode = major * 1000000 + minor * 1000 + patch, so it grows with
// the name and never depends on a run counter. A build with no name is <series>.0-dev. The app module reads both from
// here, so the phone carries no number of its own that can lag behind the releases.
val utubotVersionMajorStep = 1_000_000
val utubotVersionMinorStep = 1_000
val utubotSeriesFile = rootDir.parentFile.resolve("utubot.version")
val utubotSeries = if (utubotSeriesFile.isFile) utubotSeriesFile.readText().trim() else "0.0"
val utubotVersionName =
    System.getenv("UTUBOT_VERSION_NAME")
        ?: providers.gradleProperty("utubotVersionName").orNull
        ?: "$utubotSeries.0-dev"
val utubotVersionParts = Regex("""^(\d+)\.(\d+)\.(\d+)""").find(utubotVersionName)
    ?: error("the u-tubot version name '$utubotVersionName' must start with <major>.<minor>.<patch>")
extra["utubotVersionName"] = utubotVersionName
extra["utubotVersionCode"] =
    utubotVersionParts.groupValues[1].toInt() * utubotVersionMajorStep +
        utubotVersionParts.groupValues[2].toInt() * utubotVersionMinorStep +
        utubotVersionParts.groupValues[3].toInt()