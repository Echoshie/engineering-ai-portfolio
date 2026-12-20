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
  head.append(el("strong", "", agent.name), el("span", "tag", agent.model));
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
  $("agents").replaceChildren(...[main, ...data.agents].map(agentCard));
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

loadAgents();
connect();
