package dev.utubot.phone.shell

/** What the shell's lifecycle did: the page started or stopped, or the screen was released for good. */
enum class ShellEvent { Start, Stop, Release }

/** What the WebView must do about it. */
enum class WebAction { Resume, Pause, Destroy, None }

/**
 * [Stop] pauses the page, unless the shell listens in the background: with the wake word on the voice service
 * keeps running and the page must stay live to answer a question.
 */
fun webAction(event: ShellEvent, listensInBackground: Boolean): WebAction = when (event) {
    ShellEvent.Start -> WebAction.Resume
    ShellEvent.Stop -> if (listensInBackground) WebAction.None else WebAction.Pause
    ShellEvent.Release -> WebAction.Destroy
}