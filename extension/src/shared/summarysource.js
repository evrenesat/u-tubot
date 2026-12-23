/**
 * The Summary model's source for content scripts and the popup: every backend call goes to the background router as a
 * named message, never from the page. The prompt list and the session prompt are kept in memory for the tab/page; the
 * session prompt itself lives in storage.local through the background.
 */
import { sendMessage } from "./api.js";

export function createSummarySource({ getMeta, isAlive }) {
  let sessionPrompt = null;
  let promptsCache = null;

  async function ask(type, payload) {
    if (!isAlive()) {
      throw new Error("Extension context gone");
    }

    const answer = await sendMessage({ type, payload });

    if (!isAlive()) {
      throw new Error("Extension context gone");
    }

    return answer;
  }

  return {
    async refreshSessionPrompt() {
      const answer = await ask("sessionPrompt.get", {});
      sessionPrompt = answer?.key ?? null;
      return sessionPrompt;
    },

    getSessionPrompt() {
      return sessionPrompt;
    },

    setSessionPrompt(key) {
      sessionPrompt = key ?? null;
      if (isAlive()) {
        sendMessage({ type: "sessionPrompt.set", payload: { key: sessionPrompt } }).catch(() => {});
      }
    },

    getCachedPrompts() {
      return promptsCache;
    },

    async promptsObserve(forceReload) {
      if (promptsCache && !forceReload) {
        return promptsCache;
      }

      const list = await ask("prompts.list", {});
      promptsCache = list;
      return list;
    },

    getCachedSummary() {
      return null;
    },

    async summaryObserve(video, promptKey) {
      const payload = { video_id: video.videoId, meta: getMeta() };
      if (promptKey != null) {
        payload.prompt = promptKey;
      }
      return ask("summary", payload);
    },

    async transcribeObserve(video) {
      return ask("transcribe", { video_id: video.videoId, meta: getMeta() });
    },

    async transcriptObserve(videoId) {
      return ask("transcript", { video_id: videoId });
    },

    async forgetFailuresObserve(videoId) {
      return ask("retry", { video_id: videoId });
    },

    clearPrompts() {
      promptsCache = null;
    },
  };
}
