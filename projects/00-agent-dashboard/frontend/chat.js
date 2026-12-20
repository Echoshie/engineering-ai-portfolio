import { $, el, fileSize, short, toolName } from "./util.js";

const MAX_FILES = 5;

const chats = {}; // agent name -> { sessionId, messages: [{ role, text, files, note, error }] }
let running = null; // { stopped } while a message is being answered
let attachments = []; // { name, size, id, error }; id is set once the upload is done
let onSession = () => {};

const currentChat = () => (chats[$("chat-agent").value] ??= { sessionId: null, messages: [] });

// ---------- Messages ----------

function renderChat() {
  const box = $("messages");
  const atBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 40;
  box.replaceChildren(...currentChat().messages.map((message) => {
    const node = el("div", `message ${message.role}`);
    node.append(el("div", "text", message.text));
    if (message.files?.length) node.append(el("p", "facts", `Attached: ${message.files.join(", ")}`));
    if (message.error) node.append(el("p", "error", message.error));
    if (message.note) node.append(el("p", "facts", message.note));
    return node;
  }));
  if (atBottom) box.scrollTop = box.scrollHeight;
  renderSend();
}

function renderSend() {
  $("send").textContent = running ? "Stop" : "Send";
  $("send").disabled = !running && attachments.some((file) => !file.id && !file.error);
}

function applyChatEvent(chat, reply, event) {
  if (event.type === "session") {
    chat.sessionId = event.session_id;
    onSession(event.session_id);
  } else if (event.type === "text") {
    if (reply.afterTool && reply.text) reply.text += "\n\n";
    reply.afterTool = false;
    reply.text += event.text;
  } else if (event.type === "tool") {
    reply.afterTool = true;
    reply.note = `Using ${toolName(event.name)}`;
  } else if (event.type === "done") {
    reply.error = event.error;
    const denied = event.denied.length ? `  ·  Not permitted: ${event.denied.map(toolName).join(", ")}` : "";
    reply.note = `${short(event.input)} tokens in, ${short(event.output)} out${denied}`;
  }
}

async function sendMessage(text, files) {
  const chat = currentChat();
  const reply = { role: "reply", text: "", note: "Starting", error: null };
  chat.messages.push({ role: "user", text, files: files.map((file) => file.name) }, reply);
  const request = (running = { stopped: false });
  renderChat();
  try {
    const response = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        agent: $("chat-agent").value,
        model: $("chat-model").value || null,
        session_id: chat.sessionId,
        message: text,
        files: files.map((file) => file.id),
      }),
    });
    if (!response.ok) throw new Error((await response.json()).detail);
    const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
    let buffer = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      const lines = (buffer + value).split("\n");
      buffer = lines.pop();
      lines.filter(Boolean).forEach((line) => applyChatEvent(chat, reply, JSON.parse(line)));
      renderChat();
    }
    if (request.stopped) reply.note = "Stopped";
  } catch (error) {
    reply.note = null;
    reply.error = String(error.message);
  }
  running = null;
  renderChat();
}

// The reply stream ends by itself once the server has killed Claude.
function stopMessage() {
  if (!running) return;
  running.stopped = true;
  fetch("/api/chat/stop", { method: "POST" });
}

// ---------- Attachments ----------

function renderAttachments() {
  $("attachments").replaceChildren(...attachments.map((file) => {
    const chip = el("li", file.error ? "chip error" : "chip");
    chip.append(el("span", "", file.error
      ? `${file.name}: ${file.error}`
      : `${file.name} · ${fileSize(file.size)}${file.id ? "" : " · uploading"}`));
    const remove = el("button", "link", "×");
    remove.type = "button";
    remove.setAttribute("aria-label", `Remove ${file.name}`);
    remove.addEventListener("click", () => {
      attachments = attachments.filter((other) => other !== file);
      renderAttachments();
    });
    chip.append(remove);
    return chip;
  }));
  renderSend();
}

async function attach(file) {
  const entry = { name: file.name, size: file.size, id: null, error: null };
  attachments.push(entry);
  if (attachments.filter((other) => !other.error).length > MAX_FILES) {
    entry.error = `only ${MAX_FILES} files per message`;
    return renderAttachments();
  }
  renderAttachments();
  try {
    const response = await fetch(`/api/uploads?name=${encodeURIComponent(file.name)}`, { method: "POST", body: file });
    const result = await response.json();
    if (!response.ok) throw new Error(result.detail);
    entry.id = result.id;
  } catch (error) {
    entry.error = String(error.message);
  }
  renderAttachments();
}

const attachAll = (files) => [...files].forEach(attach);

// ---------- Setup ----------

export function selectChatAgent(name) {
  if (![...$("chat-agent").options].some((option) => option.value === name)) return;
  $("chat-agent").value = name;
  renderChat();
}

export function setChatAgents(names) {
  $("chat-agent").replaceChildren(...names.map((name) => new Option(name)));
  renderChat();
}

export function initChat(handlers) {
  onSession = handlers.onSession;

  $("chat-form").addEventListener("submit", (event) => {
    event.preventDefault();
    if (running) return stopMessage();
    const text = $("chat-input").value.trim();
    if (!text || $("send").disabled) return;
    const files = attachments.filter((file) => file.id);
    attachments = [];
    $("chat-input").value = "";
    renderAttachments();
    sendMessage(text, files);
  });
  $("chat-input").addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      if (!running) $("chat-form").requestSubmit();
    }
  });
  $("chat-agent").addEventListener("change", renderChat);
  $("new-chat").addEventListener("click", () => {
    stopMessage();
    delete chats[$("chat-agent").value];
    renderChat();
  });

  $("attach").addEventListener("click", () => $("file-input").click());
  $("file-input").addEventListener("change", () => {
    attachAll($("file-input").files);
    $("file-input").value = ""; // allow picking the same file again
  });
  $("chat-input").addEventListener("paste", (event) => {
    if (!event.clipboardData.files.length) return;
    event.preventDefault();
    attachAll(event.clipboardData.files);
  });
  // Listen on the whole page, so a missed drop does not make the browser open the file.
  addEventListener("dragover", (event) => {
    if (!event.dataTransfer.types.includes("Files")) return;
    event.preventDefault();
    $("chat-panel").classList.add("dropping");
  });
  addEventListener("dragleave", (event) => {
    if (!event.relatedTarget) $("chat-panel").classList.remove("dropping");
  });
  addEventListener("drop", (event) => {
    if (!event.dataTransfer.files.length) return;
    event.preventDefault();
    $("chat-panel").classList.remove("dropping");
    attachAll(event.dataTransfer.files);
  });

  // Closing the page should not leave Claude running.
  addEventListener("pagehide", () => running && navigator.sendBeacon("/api/chat/stop"));
}
