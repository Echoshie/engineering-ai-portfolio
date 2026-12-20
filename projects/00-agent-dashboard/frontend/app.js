import { $, el, toolName } from "./util.js";
import { initChat, selectChatAgent, setChatAgents } from "./chat.js";
import { clearSelection, initMap, setAgents, setSessions, showSession } from "./map.js";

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

function eventRow(event) {
  const row = el("li", event.event.endsWith("Failure") ? "event failed" : "event");
  const time = new Date(event.ts * 1000).toLocaleTimeString([], { hour12: false });
  let action = LABELS[event.event] || toolName(event.tool_name) || event.event;
  if (event.event === "PreToolUse") action += " …";
  if (event.event === "PostToolUseFailure") action += " failed";
  const detail = event.subagent_type ? `${event.subagent_type}: ${event.summary}` : event.summary;
  const text = el("span", "detail", detail);
  text.title = detail;
  row.append(el("time", "", time), el("span", "who", event.agent_type || "main"), el("span", "what", action), text);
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
  $("feed-empty").hidden = visible.length > 0;
  $("feed-empty").textContent = filter
    ? "No recent events for this agent."
    : "No events yet. Install the hooks, then use Claude Code in this repo.";
  $("clear-filter").hidden = !filter;
  $("clear-filter").textContent = filter ? `Showing ${filter.label} only. Show all` : "";
}

function setFilter(next) {
  filter = next;
  renderFeed();
}

// ---------- Server connection ----------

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
  setAgents(all);
  setChatAgents(all.filter((agent) => !agent.error).map((agent) => agent.name));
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
  source.addEventListener("tree", (message) => setSessions(JSON.parse(message.data)));
  source.addEventListener("events", (message) => {
    events = events.concat(JSON.parse(message.data)).slice(-2000);
    renderFeed();
  });
}

// ---------- Start ----------

initMap({
  onSelect(choice) {
    setFilter(choice?.filter ?? null);
    if (choice) selectChatAgent(choice.name);
  },
});
initChat({ onSession: showSession });
$("clear-filter").addEventListener("click", () => {
  setFilter(null);
  clearSelection();
});
loadAgents();
connect();
