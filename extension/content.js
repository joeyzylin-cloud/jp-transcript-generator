/**
 * Content script: handles VTT subtitle rendering on <video> elements,
 * and browser-side audio capture (Strategy B) for unsupported sites.
 */

(function () {
  "use strict";

  const OVERLAY_ID = "jp-transcript-overlay";
  let cues = [];
  let activeVideo = null;
  let updateRAF = null;

  /**
   * Find the most prominent video element on the page,
   * including inside iframes (same-origin only).
   */
  function findMainVideo() {
    // First check the main document
    let videos = Array.from(document.querySelectorAll("video"));

    // Check inside iframes (same-origin)
    try {
      const iframes = document.querySelectorAll("iframe");
      for (const iframe of iframes) {
        try {
          const iframeDoc = iframe.contentDocument || iframe.contentWindow?.document;
          if (iframeDoc) {
            const iframeVideos = Array.from(iframeDoc.querySelectorAll("video"));
            videos = videos.concat(iframeVideos);
          }
        } catch {
          // Cross-origin iframe, skip
        }
      }
    } catch {
      // ignore
    }

    if (videos.length === 0) return null;
    if (videos.length === 1) return videos[0];

    return videos.reduce((best, v) => {
      const rect = v.getBoundingClientRect();
      const area = rect.width * rect.height;
      const bestRect = best.getBoundingClientRect();
      const bestArea = bestRect.width * bestRect.height;
      return area > bestArea ? v : best;
    });
  }

  /**
   * Parse VTT text into an array of {start, end, text} cues.
   */
  function parseVTT(vttText) {
    const lines = vttText.trim().split("\n");
    const result = [];
    let i = 0;

    // Skip header
    while (i < lines.length && !lines[i].includes("-->")) {
      i++;
    }

    while (i < lines.length) {
      const line = lines[i];
      const match = line.match(
        /(\d{2}:\d{2}:\d{2}\.\d{3})\s*-->\s*(\d{2}:\d{2}:\d{2}\.\d{3})/
      );
      if (match) {
        const start = parseTimestamp(match[1]);
        const end = parseTimestamp(match[2]);
        i++;
        const textLines = [];
        while (i < lines.length && lines[i].trim() !== "" && !lines[i].match(/^\d+$/)) {
          textLines.push(lines[i].trim());
          i++;
        }
        if (textLines.length > 0) {
          result.push({ start, end, text: textLines.join("\n") });
        }
      } else {
        i++;
      }
    }

    return result;
  }

  function parseTimestamp(ts) {
    const parts = ts.split(":");
    const hours = parseInt(parts[0], 10);
    const mins = parseInt(parts[1], 10);
    const secs = parseFloat(parts[2]);
    return hours * 3600 + mins * 60 + secs;
  }

  /**
   * Find the video player container for overlay positioning.
   * Supports YouTube, Bahamut (ani.gamer.com.tw), and generic players.
   */
  function findPlayerContainer(video) {
    // YouTube
    const ytPlayer = video.closest(".html5-video-player") || video.closest("#movie_player");
    if (ytPlayer) return ytPlayer;

    // Bahamut Anime (ani.gamer.com.tw)
    const bahamut =
      video.closest(".videoframe") ||
      video.closest(".ani-video-player") ||
      video.closest("#animationVideo") ||
      video.closest(".video-js") ||
      video.closest('[class*="player"]');
    if (bahamut) return bahamut;

    // Generic: walk up to find a positioned container roughly video-sized
    let el = video.parentElement;
    while (el && el !== document.body) {
      const rect = el.getBoundingClientRect();
      const vRect = video.getBoundingClientRect();
      // Container should be at least as big as the video
      if (rect.width >= vRect.width * 0.9 && rect.height >= vRect.height * 0.9) {
        return el;
      }
      el = el.parentElement;
    }

    return video.parentElement || document.body;
  }

  /**
   * Create or get the subtitle overlay element.
   */
  function getOrCreateOverlay(video) {
    // Remove existing overlay from any document
    const existing = document.getElementById(OVERLAY_ID);
    if (existing) existing.remove();

    // Also check the video's own document (could be inside iframe)
    const vDoc = video.ownerDocument;
    const existingInFrame = vDoc.getElementById(OVERLAY_ID);
    if (existingInFrame) existingInFrame.remove();

    const overlay = vDoc.createElement("div");
    overlay.id = OVERLAY_ID;
    Object.assign(overlay.style, {
      position: "absolute",
      bottom: "60px",
      left: "50%",
      transform: "translateX(-50%)",
      maxWidth: "80%",
      textAlign: "center",
      pointerEvents: "none",
      zIndex: "2147483647",
      transition: "opacity 0.15s",
    });

    const container = findPlayerContainer(video);
    if (container) {
      const pos = getComputedStyle(container).position;
      if (pos === "static") {
        container.style.position = "relative";
      }
      container.appendChild(overlay);
    }

    return overlay;
  }

  /**
   * Update displayed subtitle based on current video time.
   */
  function updateSubtitle() {
    if (!activeVideo) return;

    const time = activeVideo.currentTime;
    const vDoc = activeVideo.ownerDocument;
    const overlay = vDoc.getElementById(OVERLAY_ID);
    if (!overlay) return;

    // Find matching cues
    const active = cues.filter((c) => time >= c.start && time <= c.end);

    if (active.length > 0) {
      const text = active.map((c) => c.text).join("\n");
      overlay.innerHTML = `<span style="
        background: rgba(0, 0, 0, 0.75);
        color: #fff;
        font-size: 22px;
        font-family: 'Noto Sans JP', 'Yu Gothic', 'Hiragino Sans', sans-serif;
        padding: 4px 12px;
        border-radius: 4px;
        line-height: 1.5;
        display: inline-block;
        white-space: pre-wrap;
        text-shadow: 1px 1px 2px rgba(0,0,0,0.8);
      ">${escapeHTML(text)}</span>`;
      overlay.style.opacity = "1";
    } else {
      overlay.style.opacity = "0";
    }

    updateRAF = requestAnimationFrame(updateSubtitle);
  }

  function escapeHTML(str) {
    return str
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/\n/g, "<br>");
  }

  /**
   * Mount VTT subtitle text onto the video element.
   */
  function mountVTT(vttText) {
    const video = findMainVideo();
    if (!video) {
      console.warn("[JP-Transcript] No video element found");
      return false;
    }

    // Parse cues
    cues = parseVTT(vttText);
    if (cues.length === 0) {
      console.warn("[JP-Transcript] No cues found in VTT");
      return false;
    }

    console.log(`[JP-Transcript] Loaded ${cues.length} subtitle cues`);

    // Stop previous update loop
    if (updateRAF) cancelAnimationFrame(updateRAF);

    activeVideo = video;
    getOrCreateOverlay(video);

    // Start update loop
    updateRAF = requestAnimationFrame(updateSubtitle);

    // Also update on seek
    video.addEventListener("seeked", () => {
      if (updateRAF) cancelAnimationFrame(updateRAF);
      updateRAF = requestAnimationFrame(updateSubtitle);
    });

    video.addEventListener("play", () => {
      if (updateRAF) cancelAnimationFrame(updateRAF);
      updateRAF = requestAnimationFrame(updateSubtitle);
    });

    showNotification(`Japanese subtitles loaded! (${cues.length} lines)`);
    return true;
  }

  /**
   * Strategy B: Capture audio from <video> using captureStream + MediaRecorder.
   * Records the full audio track at accelerated playback speed.
   */
  async function captureAudio(speedMultiplier = 4) {
    const video = findMainVideo();
    if (!video) throw new Error("No video element found");

    return new Promise((resolve, reject) => {
      // Remember original state
      const origTime = video.currentTime;
      const origMuted = video.muted;
      const origVolume = video.volume;
      const origRate = video.playbackRate;

      // Mute audio output (so user doesn't hear sped-up audio)
      video.muted = true;
      video.volume = 0;
      video.currentTime = 0;
      video.playbackRate = speedMultiplier;

      let stream;
      try {
        stream = video.captureStream ? video.captureStream() : video.mozCaptureStream();
      } catch (e) {
        // Restore
        video.muted = origMuted;
        video.volume = origVolume;
        video.playbackRate = origRate;
        video.currentTime = origTime;
        reject(new Error("captureStream not available (likely cross-origin or DRM): " + e.message));
        return;
      }

      // Only capture audio tracks
      const audioTracks = stream.getAudioTracks();
      if (audioTracks.length === 0) {
        video.muted = origMuted;
        video.volume = origVolume;
        video.playbackRate = origRate;
        video.currentTime = origTime;
        reject(new Error("No audio tracks found in video stream"));
        return;
      }

      const audioStream = new MediaStream(audioTracks);
      const recorder = new MediaRecorder(audioStream, { mimeType: "audio/webm;codecs=opus" });
      const chunks = [];

      recorder.ondataavailable = (e) => {
        if (e.data.size > 0) chunks.push(e.data);
      };

      recorder.onstop = () => {
        // Restore original state
        video.muted = origMuted;
        video.volume = origVolume;
        video.playbackRate = origRate;
        video.currentTime = origTime;

        const blob = new Blob(chunks, { type: "audio/webm" });
        resolve(blob);
      };

      recorder.onerror = (e) => {
        video.muted = origMuted;
        video.volume = origVolume;
        video.playbackRate = origRate;
        video.currentTime = origTime;
        reject(e.error || new Error("MediaRecorder error"));
      };

      // Start recording
      recorder.start(1000); // collect data every second
      video.play();

      // Send progress updates
      const totalDuration = video.duration;
      const progressInterval = setInterval(() => {
        const realProgress = video.currentTime / totalDuration;
        chrome.runtime.sendMessage({
          type: "CAPTURE_PROGRESS",
          progress: Math.min(realProgress, 1.0),
        });
      }, 2000);

      // Stop when video ends
      video.addEventListener(
        "ended",
        () => {
          clearInterval(progressInterval);
          if (recorder.state === "recording") {
            recorder.stop();
          }
        },
        { once: true }
      );

      // Safety timeout: max capture time = video duration / speed + buffer
      const maxWait = ((totalDuration / speedMultiplier) + 10) * 1000;
      setTimeout(() => {
        clearInterval(progressInterval);
        if (recorder.state === "recording") {
          recorder.stop();
          video.pause();
        }
      }, maxWait);
    });
  }

  /**
   * Show a brief notification overlay on the video.
   */
  function showNotification(message) {
    const video = findMainVideo();
    if (!video) return;

    const container = findPlayerContainer(video);

    const notif = video.ownerDocument.createElement("div");
    notif.textContent = message;
    Object.assign(notif.style, {
      position: "absolute",
      top: "10px",
      right: "10px",
      background: "rgba(233, 69, 96, 0.9)",
      color: "white",
      padding: "8px 16px",
      borderRadius: "6px",
      fontSize: "14px",
      fontFamily: "sans-serif",
      zIndex: "2147483647",
      pointerEvents: "none",
      transition: "opacity 0.5s",
    });

    container.appendChild(notif);

    setTimeout(() => {
      notif.style.opacity = "0";
      setTimeout(() => notif.remove(), 500);
    }, 3000);
  }

  // Listen for messages from popup/background
  chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
    if (msg.type === "MOUNT_VTT") {
      const success = mountVTT(msg.vtt);
      sendResponse({ success });
    } else if (msg.type === "CHECK_VIDEO") {
      const video = findMainVideo();
      sendResponse({ hasVideo: !!video });
    } else if (msg.type === "CAPTURE_AUDIO") {
      // Strategy B: browser-side audio capture
      showNotification("Capturing audio... Video will play at high speed (muted).");
      captureAudio(msg.speed || 4)
        .then((blob) => {
          // Convert blob to base64 to send via message passing
          const reader = new FileReader();
          reader.onload = () => {
            const base64 = reader.result.split(",")[1];
            sendResponse({ success: true, audioData: base64, mimeType: blob.type });
          };
          reader.readAsDataURL(blob);
        })
        .catch((err) => {
          sendResponse({ success: false, error: err.message });
        });
      return true; // async response
    }
    return true;
  });
})();
