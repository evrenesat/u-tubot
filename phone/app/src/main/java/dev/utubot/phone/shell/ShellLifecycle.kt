package dev.utubot.phone.shell

/** What the Activity's lifecycle tells the shell about the page. */
enum class ShellEvent { Start, Stop, Release }

/** What the shell does with its WebView on a [ShellEvent]. */
enum class WebAction { Resume, Pause, Destroy, None }

/**
 * With the wake word on, the voice service keeps running while the app is in the background and the page has to stay live to answer a question, so
 * a [ShellEvent.Stop] leaves the page alone.
 */
fun webAction(event: ShellEvent, listensInBackground: Boolean): WebAction = when (event) {
    ShellEvent.Start -> WebAction.Resume
    ShellEvent.Stop -> if (listensInBackground) WebAction.None else WebAction.Pause
    ShellEvent.Release -> WebAction.Destroy
}