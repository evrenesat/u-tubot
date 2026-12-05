package dev.utubot.phone.update

/** A status the app keeps across restarts; the transient states (checking, downloading, installing, waiting for the confirm) are not saved. */
private val TRANSIENT = setOf("Checking", "Downloading", "Installing", "AwaitingConfirm")

/** The saved name of a state, or null when the state is transient and the last saved state stays. */
internal fun savedStateName(state: UpdateState): String? = when (state) {
    UpdateState.Idle -> "Idle"
    UpdateState.UpToDate -> "UpToDate"
    UpdateState.Available -> "Available"
    UpdateState.Ready -> "Ready"
    is UpdateState.Failed -> "Failed"
    UpdateState.Checking, is UpdateState.Downloading, UpdateState.Installing, UpdateState.AwaitingConfirm -> null
}

/** The key/value pairs a status is saved as; a null value removes the key. Transient states keep the previous saved state and reason. */
internal fun statusEntries(status: UpdateStatus, previous: Map<String, String?>): Map<String, String?> {
    val feed = status.latest
    val state = status.state
    val stable = savedStateName(state)
    val name = stable ?: previous[KEY_STATE] ?: "Idle"
    val reason = if (state is UpdateState.Failed) state.reason else if (stable == null) previous[KEY_REASON] else null
    return mapOf(
        KEY_STATE to name,
        KEY_REASON to reason,
        KEY_LAST_CHECK to status.lastCheckMs.toString(),
        KEY_CODE to feed?.versionCode?.toString(),
        KEY_NAME to feed?.versionName,
        KEY_FILE to feed?.file,
        KEY_SHA to feed?.sha256,
        KEY_SIZE to feed?.size?.toString(),
    )
}

/** Rebuilds the saved status; anything missing or malformed reads as the default. */
internal fun statusFromEntries(entries: Map<String, String?>): UpdateStatus {
    val feed = entries[KEY_CODE]?.toIntOrNull()?.let { code ->
        val name = entries[KEY_NAME]
        val file = entries[KEY_FILE]
        val sha = entries[KEY_SHA]
        val size = entries[KEY_SIZE]?.toLongOrNull()
        if (name != null && file != null && sha != null && size != null) UpdateFeed(code, name, file, sha, size) else null
    }
    val state = when (entries[KEY_STATE]) {
        "UpToDate" -> UpdateState.UpToDate
        "Available" -> UpdateState.Available
        "Ready" -> UpdateState.Ready
        "Failed" -> UpdateState.Failed(entries[KEY_REASON].orEmpty().ifEmpty { "unknown error" })
        else -> UpdateState.Idle
    }
    return UpdateStatus(latest = feed, lastCheckMs = entries[KEY_LAST_CHECK]?.toLongOrNull() ?: 0L, state = state)
}

internal const val KEY_STATE = "status_state"
internal const val KEY_REASON = "status_reason"
internal const val KEY_LAST_CHECK = "status_last_check_ms"
internal const val KEY_CODE = "status_latest_code"
internal const val KEY_NAME = "status_latest_name"
internal const val KEY_FILE = "status_latest_file"
internal const val KEY_SHA = "status_latest_sha"
internal const val KEY_SIZE = "status_latest_size"
