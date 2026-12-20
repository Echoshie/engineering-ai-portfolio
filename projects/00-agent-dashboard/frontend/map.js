// The agent map: one lane per nesting level, one box per agent run, and arrows from
// each agent to the agents it started (bright) or could start (faint).

import { $, el, short, toolName } from "./util.js";

const COLORS = ["cyan", "amber", "purple", "green", "blue"];
const SVG = "http://www.w3.org/2000/svg";

let agents = []; // definitions, "main" first
let sessions = []; // trees from the server, newest first
let pinned = null; // session chosen by the user; null follows the active one
let current = null; // session shown while following
let selected = null; // box id
let drawn = ""; // what is on screen, to skip needless redraws
let onSelect = () => {};

const unusedId = (name) => `unused:${name}`;
const definition = (name) => agents.find((agent) => agent.name === name);

function colorOf(name) {
  if (name === "main") return "pink";
  const index = agents.findIndex((agent) => agent.name === name);
  return index > 0 ? COLORS[(index - 1) % COLORS.length] : "gray";
}

// Names this agent may start: null means any, [] means none.
function allowedTargets(name) {
  const agent = definition(name);
  if (!agent) return [];
  if (!agent.tools) return null;
  const tool = agent.tools.find((item) => /^(Agent|Task)\b/.test(item));
  if (!tool) return [];
  return /\((.+)\)/.exec(tool)?.[1].split(/[,\s]+/) ?? null;
}

// ---------- Data ----------

// Stay on a running session, so two active sessions do not make the map jump back and forth.
function shownSession() {
  const find = (id) => sessions.find((session) => session.id === id);
  if (pinned && find(pinned)) return find(pinned);
  const isActive = (session) => session?.status === "running";
  if (!isActive(find(current))) current = (sessions.find(isActive) ?? find(current) ?? sessions[0])?.id ?? null;
  return find(current);
}

function buildGraph(session) {
  const lanes = [];
  const edges = [];
  const visit = (node, depth, parent) => {
    (lanes[depth] ??= []).push(node);
    if (parent) edges.push({ from: parent.id, to: node.id, used: true, active: node.status === "running" });
    // Newest runs come first, so the interesting ones need no scrolling.
    [...node.children].reverse().forEach((child) => visit(child, depth + 1, node));
  };
  const root = session ?? { id: unusedId("main"), name: "main", status: "unused", children: [] };
  visit(root, 0, null);

  const seen = new Set(lanes.flat().map((node) => node.name));
  const unused = agents
    .filter((agent) => agent.name !== "main" && !seen.has(agent.name))
    .map((agent) => ({ id: unusedId(agent.name), name: agent.name, status: agent.error ? "failed" : "unused", children: [] }));
  if (unused.length) (lanes[1] ??= []).push(...unused);

  // One faint arrow per possible launcher name is enough, even if that agent ran many times.
  const launchers = new Map(lanes.flat().map((node) => [node.name, node]));
  for (const [name, node] of launchers) {
    const targets = allowedTargets(name);
    for (const target of unused) {
      if (target.name !== name && (targets === null || targets.includes(target.name))) {
        edges.push({ from: node.id, to: target.id, used: false });
      }
    }
  }
  return { lanes, edges };
}

// ---------- Drawing ----------

function box(node) {
  const button = el("button", `box ${colorOf(node.name)} ${node.status}`);
  button.type = "button";
  button.dataset.id = node.id;
  button.setAttribute("aria-pressed", String(node.id === selected));
  button.append(el("span", "box-title", node.name));
  const state = el("span", "box-state");
  const doing = node.current && toolName(node.current.tool);
  state.append(el("span", `status ${node.status}`, node.status === "unused" ? "not used" : node.status));
  const detail = doing || node.task || "";
  if (detail) state.append(el("span", "box-detail", detail));
  button.append(state);
  button.title = node.task || definition(node.name)?.description || node.name;
  button.addEventListener("click", () => select(node.id));
  return button;
}

const laneTitle = (depth) =>
  ["Main session", "Subagents"][depth] ?? `Nested subagents, level ${depth}`;

function drawEdges(edges) {
  const svg = $("map-edges");
  const canvas = $("map-canvas");
  svg.setAttribute("width", canvas.scrollWidth);
  svg.setAttribute("height", canvas.scrollHeight);
  const boxes = new Map([...canvas.querySelectorAll(".box")].map((node) => [node.dataset.id, node]));
  const paths = [];
  for (const edge of edges) {
    const from = boxes.get(edge.from);
    const to = boxes.get(edge.to);
    if (!from || !to) continue;
    const x1 = from.offsetLeft + from.offsetWidth / 2;
    const y1 = from.offsetTop + from.offsetHeight;
    const x2 = to.offsetLeft + to.offsetWidth / 2;
    const sameLane = to.offsetTop <= from.offsetTop;
    const y2 = sameLane ? to.offsetTop + to.offsetHeight + 8 : to.offsetTop - 8;
    const bend = sameLane ? 34 : Math.max(24, (y2 - y1) / 2);
    const path = document.createElementNS(SVG, "path");
    path.setAttribute("d", `M${x1},${y1} C${x1},${y1 + bend} ${x2},${sameLane ? y2 + bend : y2 - bend} ${x2},${y2}`);
    path.setAttribute("class", `edge ${edge.used ? "used" : ""} ${edge.active ? "active" : ""}`);
    path.setAttribute("marker-end", `url(#arrow${edge.used ? "-used" : ""})`);
    paths.push(path);
  }
  // Used arrows are drawn last so they stay on top.
  paths.sort((a, b) => a.classList.contains("used") - b.classList.contains("used"));
  svg.querySelectorAll(".edge").forEach((path) => path.remove());
  svg.append(...paths);
}

let edgesOnScreen = [];

function render() {
  const session = shownSession();
  const options = sessions.map((s) => ({ id: s.id, label: `${s.name} ${s.id.slice(0, 8)} · ${s.status}` }));
  const graph = buildGraph(session);
  const ids = new Set(graph.lanes.flat().map((node) => node.id));
  if (selected && !ids.has(selected)) {
    selected = null;
    onSelect(null); // the event filter belonged to that box
  }

  const state = JSON.stringify([graph, options, pinned, selected, agents.length]);
  if (state === drawn) return;
  drawn = state;

  const follow = new Option("Follow active session", "");
  $("session-select").replaceChildren(follow, ...options.map((o) => new Option(o.label, o.id)));
  $("session-select").value = session?.id === pinned ? pinned : "";
  $("session-task").textContent = session ? `${session.id.slice(0, 8)}  ${session.task}` : "No session yet";

  const focused = document.activeElement?.dataset?.id;
  $("lanes").replaceChildren(...graph.lanes.map((nodes, depth) => {
    const lane = el("section", `lane lane-${Math.min(depth, 3)}`);
    const grid = el("div", "lane-boxes");
    grid.append(...nodes.map(box));
    lane.append(el("h3", "", laneTitle(depth)), grid);
    return lane;
  }));
  if (focused) document.querySelector(`.box[data-id="${CSS.escape(focused)}"]`)?.focus();
  edgesOnScreen = graph.edges;
  drawEdges(edgesOnScreen);
  renderCounters(graph.lanes.flat());
  renderDetails(graph.lanes.flat().find((node) => node.id === selected));
}

// ---------- Side panel ----------

function renderCounters(nodes) {
  const count = (...states) => nodes.filter((node) => states.includes(node.status)).length;
  const values = [
    ["Running", count("running")],
    ["Done", count("done", "idle")],
    ["Failed or stopped", count("failed", "stopped", "quiet")],
    ["Not used", count("unused")],
  ];
  $("counters").replaceChildren(...values.map(([label, value]) => {
    const item = el("div", "counter");
    item.append(el("strong", "", value), el("span", "", label));
    return item;
  }));
}

function tokenText(tokens) {
  if (!tokens) return "";
  const share = tokens.input ? Math.round((100 * tokens.cached) / tokens.input) : 0;
  return `${short(tokens.input)} in (${share}% cached), ${short(tokens.output)} out`;
}

function renderDetails(node) {
  const panel = $("details");
  if (!node) return panel.replaceChildren(el("p", "muted", "Select a box to see its details and chat with that agent."));
  const agent = definition(node.name);
  const head = el("div", "row");
  head.append(el("strong", "", node.name), el("span", "tag", node.model || agent?.model || "default model"));
  if (agent?.scope === "user") head.append(el("span", "tag", "user"));
  panel.replaceChildren(head);
  const add = (className, text) => text && panel.append(el("p", className, text));
  add("error", agent?.error);
  add("muted", agent?.description);
  add("", node.task && `Task: ${node.task}`);
  add("", node.current && `Now: ${toolName(node.current.tool)} ${node.current.summary}`);
  if (node.status !== "unused") {
    const calls = `${node.tool_calls} tool ${node.tool_calls === 1 ? "call" : "calls"}`;
    add("facts", [calls, tokenText(node.tokens)].filter(Boolean).join("  ·  "));
  }
  if (agent) add("tools", agent.tools ? agent.tools.join(" · ") : "All tools");
}

function select(id) {
  selected = id === selected ? null : id;
  render();
  const session = shownSession();
  const node = selected && buildGraph(session).lanes.flat().find((item) => item.id === selected);
  if (!node) return onSelect(null);
  const isRoot = node.id === session?.id;
  onSelect({
    name: node.name,
    filter: {
      label: node.name,
      matches: node.id.startsWith("unused:")
        ? (event) => (event.agent_type || "main") === node.name
        : (event) => event.session_id === session.id && (isRoot ? !event.agent_id : event.agent_id === node.id),
    },
  });
}

// ---------- Public ----------

export function setAgents(list) {
  agents = list;
  render();
}

export function setSessions(list) {
  sessions = list;
  render();
}

// A chat sent from this page stays on the map until the user picks something else.
export function showSession(id) {
  pinned = id;
  render();
}

export function clearSelection() {
  selected = null;
  render();
}

export function initMap(handlers) {
  onSelect = handlers.onSelect;
  $("session-select").addEventListener("change", () => {
    pinned = $("session-select").value || null;
    selected = null;
    onSelect(null);
    render();
  });
  new ResizeObserver(() => drawEdges(edgesOnScreen)).observe($("lanes"));
}
