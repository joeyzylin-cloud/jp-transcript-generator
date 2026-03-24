const serverDot = document.getElementById("serverDot");
const serverText = document.getElementById("serverText");
const transcribeBtn = document.getElementById("transcribeBtn");
const uploadToggle = document.getElementById("uploadToggle");
const uploadArea = document.getElementById("uploadArea");
const fileInput = document.getElementById("fileInput");
const progressContainer = document.getElementById("progressContainer");
const progressFill = document.getElementById("progressFill");
const progressText = document.getElementById("progressText");
const errorBox = document.getElementById("errorBox");

let serverOnline = false;
let uiPollTimer = null;

// --- Server health check ---
async function checkServer() {
  try {
    const res = await chrome.runtime.sendMessage({ type: "CHECK_SERVER" });
    serverOnline = res?.online ?? false;
  } catch {
    serverOnline = false;
  }

  serverDot.className = `dot ${serverOnline ? "online" : "offline"}`;
  serverText.textContent = serverOnline ? "Online" : "Offline — start server first";
  transcribeBtn.disabled = !serverOnline;
}

// --- Error display ---
function showError(msg) {
  errorBox.textContent = msg;
  errorBox.classList.add("active");
}
function hideError() {
  errorBox.classList.remove("active");
}

// --- Progress UI (reads state from storage, set by background.js) ---
const STATUS_LABELS = {
  pending: "Queued...",
  capturing: "Capturing audio from browser...",
  downloading: "Downloading audio...",
  segmenting: "Splitting audio...",
  transcribing: "Transcribing with Whisper...",
  post_processing: "Post-processing subtitles...",
  completed: "Done!",
  failed: "Failed",
};

function startUIPolling() {
  progressContainer.classList.add("active");
  transcribeBtn.disabled = true;
  transcribeBtn.textContent = "Processing...";
  hideError();

  uiPollTimer = setInterval(async () => {
    try {
      const task = await chrome.runtime.sendMessage({ type: "GET_TASK_STATE" });

      if (!task) {
        // Task finished (cleared by background)
        stopUIPolling();
        progressFill.style.width = "100%";
        progressText.textContent = "Done!";
        transcribeBtn.textContent = "Generate Japanese Subtitles";
        transcribeBtn.disabled = false;
        return;
      }

      const pct = Math.round((task.progress || 0) * 100);
      progressFill.style.width = `${pct}%`;

      let label = STATUS_LABELS[task.status] || task.status;
      if (task.status === "transcribing" && task.segments_total > 0) {
        label += ` (${task.segments_done}/${task.segments_total})`;
      }
      progressText.textContent = `${label} — ${pct}%`;

      if (task.status === "failed") {
        stopUIPolling();
        showError(task.error || "Transcription failed");
        transcribeBtn.textContent = "Generate Japanese Subtitles";
        transcribeBtn.disabled = false;
      }
    } catch (e) {
      // Extension context may be invalid
    }
  }, 1500);
}

function stopUIPolling() {
  clearInterval(uiPollTimer);
  uiPollTimer = null;
}

// --- Transcribe button ---
transcribeBtn.addEventListener("click", async () => {
  hideError();

  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab) {
    showError("No active tab found");
    return;
  }

  // Check for video element
  let hasVideo = false;
  try {
    const results = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: () => {
        // Check main document
        if (document.querySelector("video")) return true;
        // Check same-origin iframes
        const iframes = document.querySelectorAll("iframe");
        for (const iframe of iframes) {
          try {
            const doc = iframe.contentDocument || iframe.contentWindow?.document;
            if (doc && doc.querySelector("video")) return true;
          } catch { /* cross-origin */ }
        }
        return false;
      },
    });
    hasVideo = results?.[0]?.result;
  } catch {
    showError("Cannot access this page");
    return;
  }

  if (!hasVideo) {
    showError("No video element detected on this page");
    return;
  }

  transcribeBtn.disabled = true;
  transcribeBtn.textContent = "Starting...";

  // Delegate to background service worker
  const result = await chrome.runtime.sendMessage({
    type: "START_TRANSCRIBE",
    url: tab.url,
    tabId: tab.id,
  });

  if (!result?.success) {
    showError(result?.error || "Failed to connect to server");
    transcribeBtn.textContent = "Generate Japanese Subtitles";
    transcribeBtn.disabled = false;
    return;
  }

  if (result.cached) {
    progressContainer.classList.add("active");
    progressFill.style.width = "100%";
    progressText.textContent = "Done! (cached)";
    transcribeBtn.textContent = "Generate Japanese Subtitles";
    transcribeBtn.disabled = false;
  } else {
    startUIPolling();
  }
});

// --- Upload ---
uploadToggle.addEventListener("click", () => {
  uploadArea.classList.toggle("active");
});

uploadArea.addEventListener("click", () => fileInput.click());

uploadArea.addEventListener("dragover", (e) => {
  e.preventDefault();
  uploadArea.style.borderColor = "#4ecca3";
});
uploadArea.addEventListener("dragleave", () => {
  uploadArea.style.borderColor = "#333";
});
uploadArea.addEventListener("drop", (e) => {
  e.preventDefault();
  uploadArea.style.borderColor = "#333";
  if (e.dataTransfer.files.length > 0) {
    uploadFile(e.dataTransfer.files[0]);
  }
});

fileInput.addEventListener("change", () => {
  if (fileInput.files.length > 0) {
    uploadFile(fileInput.files[0]);
  }
});

async function uploadFile(file) {
  hideError();
  transcribeBtn.disabled = true;

  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });

  // Read file as base64 to send through message passing
  const reader = new FileReader();
  reader.onload = async () => {
    const base64 = reader.result.split(",")[1]; // strip data URL prefix

    const result = await chrome.runtime.sendMessage({
      type: "START_TRANSCRIBE_UPLOAD",
      fileData: base64,
      fileName: file.name,
      tabId: tab?.id,
    });

    if (!result?.success) {
      showError(result?.error || "Upload failed — is server running?");
      transcribeBtn.disabled = false;
      return;
    }

    if (result.cached) {
      progressContainer.classList.add("active");
      progressFill.style.width = "100%";
      progressText.textContent = "Done! (cached)";
      transcribeBtn.disabled = false;
    } else {
      startUIPolling();
    }
  };

  reader.readAsDataURL(file);
}

// --- Restore state on popup open ---
async function init() {
  await checkServer();

  // Check if there's an active task (from before popup was closed)
  const task = await chrome.runtime.sendMessage({ type: "GET_TASK_STATE" });
  if (task && task.status !== "completed" && task.status !== "failed") {
    startUIPolling();
  }
}

init();
