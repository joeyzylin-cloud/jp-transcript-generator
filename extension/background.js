/**
 * Service Worker: handles transcription lifecycle, polling, and VTT delivery.
 * Supports auto-fallback: Strategy A (yt-dlp) → Strategy B (browser capture) → Strategy C (manual upload).
 */

const SERVER = "http://127.0.0.1:8000";
const KEEP_ALIVE_ALARM = "keep-alive";
const POLL_ALARM = "poll-task";

// --- Keep-alive mechanism ---
chrome.alarms.create(KEEP_ALIVE_ALARM, { periodInMinutes: 0.4 });

chrome.alarms.onAlarm.addListener(async (alarm) => {
  if (alarm.name === KEEP_ALIVE_ALARM) {
    const data = await chrome.storage.local.get("activeTask");
    if (data.activeTask) {
      console.log("[JP-Transcript] Service worker kept alive for task:", data.activeTask.taskId);
    }
  }

  if (alarm.name === POLL_ALARM) {
    await pollTask();
  }
});

// --- Task polling (runs in background, survives popup close) ---
async function pollTask() {
  const data = await chrome.storage.local.get("activeTask");
  if (!data.activeTask) return;

  const { taskId, tabId } = data.activeTask;

  try {
    const res = await fetch(`${SERVER}/task/${taskId}`);

    if (!res.ok) {
      console.warn("[JP-Transcript] Task not found or error, clearing:", taskId);
      chrome.alarms.clear(POLL_ALARM);
      await chrome.storage.local.set({ activeTask: null });
      return;
    }

    const task = await res.json();

    // Update stored state so popup can read it
    await chrome.storage.local.set({
      activeTask: { ...data.activeTask, ...task },
    });

    if (task.status === "completed") {
      chrome.alarms.clear(POLL_ALARM);
      await fetchAndMountVTT(taskId, tabId);
      await chrome.storage.local.set({ activeTask: null });
    } else if (task.status === "failed") {
      chrome.alarms.clear(POLL_ALARM);
      await chrome.storage.local.set({ activeTask: null });
    }
  } catch (e) {
    console.error("[JP-Transcript] Poll error:", e);
    chrome.alarms.clear(POLL_ALARM);
    await chrome.storage.local.set({ activeTask: null });
  }
}

async function fetchAndMountVTT(taskId, tabId) {
  try {
    const res = await fetch(`${SERVER}/task/${taskId}/vtt`);
    const vtt = await res.text();

    if (tabId) {
      chrome.tabs.sendMessage(tabId, { type: "MOUNT_VTT", vtt });
    }
  } catch (e) {
    console.error("[JP-Transcript] Failed to fetch/mount VTT:", e);
  }
}

// --- Message handling from popup ---
chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (msg.type === "START_TRANSCRIBE") {
    handleStartTranscribe(msg.url, msg.tabId).then(sendResponse);
    return true;
  }

  if (msg.type === "START_TRANSCRIBE_UPLOAD") {
    handleUpload(msg.fileData, msg.fileName, msg.tabId).then(sendResponse);
    return true;
  }

  if (msg.type === "CHECK_SERVER") {
    fetch(`${SERVER}/health`, { signal: AbortSignal.timeout(3000) })
      .then((res) => res.json())
      .then((data) => sendResponse({ online: data.status === "ok" }))
      .catch(() => sendResponse({ online: false }));
    return true;
  }

  if (msg.type === "GET_TASK_STATE") {
    chrome.storage.local.get("activeTask", (data) => {
      sendResponse(data.activeTask || null);
    });
    return true;
  }

  // Progress updates from content script during audio capture
  if (msg.type === "CAPTURE_PROGRESS") {
    chrome.storage.local.get("activeTask", async (data) => {
      if (data.activeTask && data.activeTask.status === "capturing") {
        await chrome.storage.local.set({
          activeTask: {
            ...data.activeTask,
            progress: msg.progress * 0.5, // capture is first 50% of the process
          },
        });
      }
    });
    return false;
  }
});

async function handleStartTranscribe(url, tabId) {
  try {
    // Try Strategy A: server-side yt-dlp download
    const res = await fetch(`${SERVER}/transcribe`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url }),
    });

    if (res.status === 422) {
      // yt-dlp doesn't support this URL — auto-fallback to Strategy B
      console.log("[JP-Transcript] yt-dlp unsupported, falling back to browser capture");
      return await handleBrowserCapture(url, tabId);
    }

    const data = await res.json();

    if (data.status === "completed" && data.cached) {
      await fetchAndMountVTT(data.task_id, tabId);
      return { success: true, cached: true, taskId: data.task_id };
    }

    // Store task and start polling
    await chrome.storage.local.set({
      activeTask: {
        taskId: data.task_id,
        tabId,
        status: data.status,
        progress: 0,
        segments_total: 0,
        segments_done: 0,
      },
    });

    chrome.alarms.create(POLL_ALARM, { periodInMinutes: 0.05 });
    return { success: true, taskId: data.task_id };
  } catch (e) {
    return { success: false, error: e.message };
  }
}

/**
 * Strategy B: Capture audio from the browser tab and upload to server.
 */
async function handleBrowserCapture(url, tabId) {
  try {
    // Update state to show capture progress
    await chrome.storage.local.set({
      activeTask: {
        taskId: "capturing",
        tabId,
        status: "capturing",
        progress: 0,
        segments_total: 0,
        segments_done: 0,
      },
    });

    // Ask content script to capture audio from the video
    const captureResult = await chrome.tabs.sendMessage(tabId, {
      type: "CAPTURE_AUDIO",
      speed: 4,
    });

    if (!captureResult?.success) {
      await chrome.storage.local.set({ activeTask: null });
      return {
        success: false,
        error: `Browser capture failed: ${captureResult?.error || "unknown error"}. Please use "Upload Audio File" instead.`,
        fallbackToUpload: true,
      };
    }

    // Upload the captured audio to server
    const binaryStr = atob(captureResult.audioData);
    const bytes = new Uint8Array(binaryStr.length);
    for (let i = 0; i < binaryStr.length; i++) {
      bytes[i] = binaryStr.charCodeAt(i);
    }

    const formData = new FormData();
    formData.append("file", new Blob([bytes], { type: captureResult.mimeType }), "capture.webm");

    const res = await fetch(`${SERVER}/transcribe/upload`, {
      method: "POST",
      body: formData,
    });

    const data = await res.json();

    if (data.status === "completed" && data.cached) {
      await fetchAndMountVTT(data.task_id, tabId);
      await chrome.storage.local.set({ activeTask: null });
      return { success: true, cached: true, taskId: data.task_id };
    }

    await chrome.storage.local.set({
      activeTask: {
        taskId: data.task_id,
        tabId,
        status: data.status,
        progress: 0.5, // capture done, now transcribing
        segments_total: 0,
        segments_done: 0,
      },
    });

    chrome.alarms.create(POLL_ALARM, { periodInMinutes: 0.05 });
    return { success: true, taskId: data.task_id, strategy: "browser_capture" };
  } catch (e) {
    await chrome.storage.local.set({ activeTask: null });
    return {
      success: false,
      error: `Browser capture failed: ${e.message}. Please use "Upload Audio File" instead.`,
      fallbackToUpload: true,
    };
  }
}

async function handleUpload(fileData, fileName, tabId) {
  try {
    const binaryStr = atob(fileData);
    const bytes = new Uint8Array(binaryStr.length);
    for (let i = 0; i < binaryStr.length; i++) {
      bytes[i] = binaryStr.charCodeAt(i);
    }

    const formData = new FormData();
    formData.append("file", new Blob([bytes]), fileName);

    const res = await fetch(`${SERVER}/transcribe/upload`, {
      method: "POST",
      body: formData,
    });

    const data = await res.json();

    if (data.status === "completed" && data.cached) {
      await fetchAndMountVTT(data.task_id, tabId);
      return { success: true, cached: true, taskId: data.task_id };
    }

    await chrome.storage.local.set({
      activeTask: {
        taskId: data.task_id,
        tabId,
        status: data.status,
        progress: 0,
        segments_total: 0,
        segments_done: 0,
      },
    });

    chrome.alarms.create(POLL_ALARM, { periodInMinutes: 0.05 });
    return { success: true, taskId: data.task_id };
  } catch (e) {
    return { success: false, error: e.message };
  }
}
