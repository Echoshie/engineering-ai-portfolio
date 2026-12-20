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

loadAgents();
