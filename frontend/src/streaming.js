import { useState } from "react";

export function restoreComposerQuestion(draft, submitted, savedMessages = []) {
  if (draft.trim()) return draft;
  const completed = savedMessages.at(-2)?.role === 'user'
    && savedMessages.at(-2)?.content === submitted
    && savedMessages.at(-1)?.role === 'assistant';
  return completed ? '' : submitted;
}

export async function streamAnswer(api, path, body, controller, onEvent) {
  const timeout = setTimeout(() => controller.abort("timeout"), 250000);
  try {
    const response = await fetch(api + path, {
      method: "POST", headers: {"Content-Type":"application/json"},
      body: JSON.stringify(body), signal: controller.signal
    });
    if (!response.ok) {
      const data = await response.json();
      throw new Error(typeof data.detail === "string" ? data.detail : "Unable to start this response.");
    }
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let result = null;
    while (true) {
      const {value, done} = await reader.read();
      buffer += decoder.decode(value, {stream:!done});
      if (done && buffer.trim()) buffer += "\n";
      const lines = buffer.split("\n");
      buffer = lines.pop();
      for (const line of lines) {
        if (!line.trim()) continue;
        const event = JSON.parse(line);
        if (event.type === "error") throw new Error(event.detail);
        if (event.type === "final") result = event;
        onEvent(event);
      }
      if (done) break;
    }
    if (!result) throw new Error("The response ended before finalization. Reopen the chat to check saved messages.");
    return result;
  } finally {
    clearTimeout(timeout);
  }
}

export function usePerformanceMode() {
  const [mode, setMode] = useState(() => {
    const value = localStorage.getItem("pdf-intelligence-performance-mode");
    return ["turbo", "balanced", "deep"].includes(value) ? value : "balanced";
  });
  function changeMode(value) {
    localStorage.setItem("pdf-intelligence-performance-mode", value);
    setMode(value);
  }
  return [mode, changeMode];
}
