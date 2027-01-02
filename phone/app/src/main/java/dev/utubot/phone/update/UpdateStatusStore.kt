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

/** The key/value pairs a status is saved as; a null value removes the key. A transient state after a failure saves Idle, otherwise it keeps the previous saved state. */
internal fun statusEntries(status: UpdateStatus, previous: Map<String, String?>): Map<String, String?> {
    val feed = status.latest
    val state = status.state
    val stable = savedStateName(state)
    val name = when {
        stable != null -> stable
        previous[KEY_STATE] == "Failed" -> "Idle"
        else -> previous[KEY_STATE] ?: "Idle"
    }
    val reason = (state as? UpdateState.Failed)?.reason
    return mapOf(
        KEY_STATE to name,
        KEY_REASON to reason,
        KEY_LAST_CHECK to status.lastCheckMs.toString(),
        KEY_CODE to feed?.versionCode?.toString(),
        KEY_NAME to feed?.versionName,
        KEY_FILE to feed?.file,
        KEY_SHA to feed?.sha256,
        KEY_SIZE to feed?.size?.toString(),
        KEY_NOTES to feed?.changelog?.joinToString("\n")?.ifEmpty { null },
        KEY_FEED_NOTES to feed?.notes?.ifEmpty { null },
        KEY_NOTES_TITLE to feed?.notesTitle?.ifEmpty { null },
    )
}

/**
 * The state a restarted process shows, computed from the saved state against the installed version: a feed that is not newer
 * than [installed] is up to date (a restart after an install), a newer one is waiting (even when the saved state is up to date
 * because the process died during a download or while the installer prompt was pending).
 */
internal fun restoredState(saved: UpdateState, latest: UpdateFeed?, installed: Int): UpdateState = when {
    latest == null -> saved
    !isNewer(latest, installed) -> UpdateState.UpToDate
    saved == UpdateState.Ready || saved is UpdateState.Failed -> saved
    else -> UpdateState.Available
}

/** Rebuilds the saved status against [installed]; anything missing or malformed reads as the default. */
internal fun statusFromEntries(entries: Map<String, String?>, installed: Int): UpdateStatus {
    val feed = entries[KEY_CODE]?.toIntOrNull()?.let { code ->
        val name = entries[KEY_NAME]
        val file = entries[KEY_FILE]
        val sha = entries[KEY_SHA]
        val size = entries[KEY_SIZE]?.toLongOrNull()
        val notes = entries[KEY_NOTES]?.split("\n") ?: emptyList()
        if (name != null && file != null && sha != null && size != null) {
            UpdateFeed(
                code,
                name,
                file,
                sha,
                size,
                entries[KEY_FEED_NOTES].orEmpty(),
                entries[KEY_NOTES_TITLE].orEmpty(),
                notes,
            )
        } else {
            null
        }
    }
    val saved = when (entries[KEY_STATE]) {
        "UpToDate" -> UpdateState.UpToDate
        "Available" -> UpdateState.Available
        "Ready" -> UpdateState.Ready
        "Failed" -> UpdateState.Failed(entries[KEY_REASON].orEmpty().ifEmpty { "unknown error" })
        else -> UpdateState.Idle
    }
    return UpdateStatus(latest = feed, lastCheckMs = entries[KEY_LAST_CHECK]?.toLongOrNull() ?: 0L, state = restoredState(saved, feed, installed))
}

internal const val KEY_STATE = "status_state"
internal const val KEY_REASON = "status_reason"
internal const val KEY_LAST_CHECK = "status_last_check_ms"
internal const val KEY_CODE = "status_latest_code"
internal const val KEY_NAME = "status_latest_name"
internal const val KEY_FILE = "status_latest_file"
internal const val KEY_SHA = "status_latest_sha"
internal const val KEY_SIZE = "status_latest_size"
internal const val KEY_NOTES = "status_latest_notes"
internal const val KEY_FEED_NOTES = "status_latest_feed_notes"
internal const val KEY_NOTES_TITLE = "status_latest_notes_title"
