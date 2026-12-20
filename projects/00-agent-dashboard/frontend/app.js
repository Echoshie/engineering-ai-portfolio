// All text from agents, tools and transcripts is inserted with textContent, never as HTML.

const $ = (id) => document.getElementById(id);

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

// ---------- Agent list ----------

function agentCard(agent) {
  const card = el("li", "agent");
  const head = el("div", "row");
  const name = el("button", "link", agent.name);
  name.title = "Chat with this agent";
  name.disabled = Boolean(agent.error);
  name.addEventListener("click", () => {
    $("chat-agent").value = agent.name;
    renderChat();
    $("chat-input").focus();
  });
  head.append(name, el("span", "tag", agent.model));
  if (agent.scope === "user") head.append(el("span", "tag", "user"));
  card.append(head);
  card.append(el("p", agent.error ? "error" : "muted", agent.error || agent.description));
  card.append(el("p", "tools", agent.tools ? agent.tools.join(" · ") : "All tools"));
  return card;
}

async function loadAgents() {
  const data = await (await fetch("/api/agents")).json();
  $("repo").textContent = data.repo;
  const main = {
    name: "main",
    model: "session default",
    description: "The session you type into. It starts the other agents.",
    tools: null,
  };
  const all = [main, ...data.agents];
  $("agents").replaceChildren(...all.map(agentCard));
  $("chat-agent").replaceChildren(...all.filter((a) => !a.error).map((a) => new Option(a.name)));
  renderChat();
}

// ---------- Live event feed ----------

const MAX_ROWS = 300;
let events = [];
let filter = null; // { label, matches(event) }

const LABELS = {
  SessionStart: "session started",
  SessionEnd: "session ended",
  UserPromptSubmit: "prompt",
  SubagentStart: "started",
  SubagentStop: "finished",
  Stop: "finished turn",
  StopFailure: "failed",
  Interrupt: "interrupted",
};

// "mcp__Some_Server__do_it" -> "do_it"
const toolName = (name) => (name || "").replace(/^mcp__.+?__/, "");

const agentOf = (event) => event.agent_type || "main";

function eventRow(event) {
  const row = el("li", event.event.endsWith("Failure") ? "event failed" : "event");
  const time = new Date(event.ts * 1000).toLocaleTimeString([], { hour12: false });
  let action = LABELS[event.event] || toolName(event.tool_name) || event.event;
  if (event.event === "PreToolUse") action += " …";
  if (event.event === "PostToolUseFailure") action += " failed";
  const detail = event.subagent_type
    ? `${event.subagent_type}: ${event.summary}`
    : event.summary;
  row.append(el("time", "", time), el("span", "who", agentOf(event)), el("span", "what", action));
  const text = el("span", "detail", detail);
  text.title = detail;
  row.append(text);
  return row;
}

function renderFeed() {
  // A finished tool call replaces its "started" row, so each call takes one line.
  const finished = new Set(
    events.filter((e) => e.event.startsWith("PostToolUse")).map((e) => e.tool_use_id),
  );
  const visible = events.filter((e) =>
    !(e.event === "PreToolUse" && finished.has(e.tool_use_id)) && (!filter || filter.matches(e)));
  $("feed").replaceChildren(...visible.slice(-MAX_ROWS).reverse().map(eventRow));
  $("feed-empty").hidden = events.length > 0;
  $("clear-filter").hidden = !filter;
  $("clear-filter").textContent = filter ? `Showing ${filter.label} only. Show all` : "";
}

function setFilter(next) {
  filter = next;
  renderFeed();
}
$("clear-filter").addEventListener("click", () => setFilter(null));

// ---------- Session tree ----------

const compact = new Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 1 });

function tokenText(tokens) {
  if (!tokens) return "";
  const share = tokens.input ? Math.round((100 * tokens.cached) / tokens.input) : 0;
  return `${compact.format(tokens.input)} in (${share}% cached), ${compact.format(tokens.output)} out`;
}

function treeNode(node, sessionId) {
  const isRoot = node.id === sessionId;
  const item = el("li", "node");
  const head = el("div", "row");
  const name = el("button", "link", node.name);
  name.title = "Show only this agent's events";
  name.addEventListener("click", () => setFilter({
    label: isRoot ? `${node.name} in ${sessionId.slice(0, 8)}` : `${node.name} ${node.id.slice(0, 8)}`,
    matches: (e) => e.session_id === sessionId && (isRoot ? !e.agent_id : e.agent_id === node.id),
  }));
  head.append(el("span", `status ${node.status}`, node.status), name);
  if (isRoot) head.append(el("code", "muted", sessionId.slice(0, 8)));
  if (node.model) head.append(el("span", "tag", node.model));
  head.append(el("span", "task", node.task));
  item.append(head);

  const now = node.current && `Now: ${toolName(node.current.tool)} ${node.current.summary}`;
  const facts = [now, `${node.tool_calls} tool ${node.tool_calls === 1 ? "call" : "calls"}`, tokenText(node.tokens)];
  item.append(el("p", "facts", facts.filter(Boolean).join("  ·  ")));
  if (node.children.length) {
    const children = el("ul");
    children.append(...node.children.map((child) => treeNode(child, sessionId)));
    item.append(children);
  }
  return item;
}

function renderTree(sessions) {
  $("tree").replaceChildren(...sessions.map((session) => treeNode(session, session.id)));
  $("tree-empty").hidden = sessions.length > 0;
}

function connect() {
  const source = new EventSource("/api/events");
  const status = (text) => { $("connection").textContent = text; };
  source.onopen = () => status("Live");
  source.onerror = () => status("Disconnected, retrying");
  source.addEventListener("snapshot", (message) => {
    events = JSON.parse(message.data);
    renderFeed();
  });
  source.addEventListener("tree", (message) => renderTree(JSON.parse(message.data)));
  source.addEventListener("events", (message) => {
    events = events.concat(JSON.parse(message.data)).slice(-2000);
    renderFeed();
  });
}

// ---------- Chat ----------

const chats = {}; // agent name -> { sessionId, messages: [{ role, text, note, error }] }
let running = null; // { stopped } while a message is being answered

const currentChat = () => (chats[$("chat-agent").value] ??= { sessionId: null, messages: [] });

function renderChat() {
  const box = $("messages");
  const atBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 40;
  box.replaceChildren(...currentChat().messages.map((message) => {
    const node = el("div", `message ${message.role}`);
    node.append(el("div", "text", message.text));
    if (message.error) node.append(el("p", "error", message.error));
    if (message.note) node.append(el("p", "facts", message.note));
    return node;
  }));
  if (atBottom) box.scrollTop = box.scrollHeight;
  $("send").textContent = running ? "Stop" : "Send";
}

function applyChatEvent(chat, reply, event) {
  if (event.type === "session") {
    chat.sessionId = event.session_id;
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
    reply.note = `${compact.format(event.input)} tokens in, ${compact.format(event.output)} out${denied}`;
  }
}

async function sendMessage(text) {
  const chat = currentChat();
  const reply = { role: "reply", text: "", note: "Starting", error: null };
  chat.messages.push({ role: "user", text }, reply);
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

// Closing the page should not leave Claude running.
addEventListener("pagehide", () => running && navigator.sendBeacon("/api/chat/stop"));

$("chat-form").addEventListener("submit", (event) => {
  event.preventDefault();
  if (running) return stopMessage();
  const text = $("chat-input").value.trim();
  if (!text) return;
  $("chat-input").value = "";
  sendMessage(text);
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

loadAgents();
connect();
