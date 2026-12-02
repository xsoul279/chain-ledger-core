"use strict";

const $ = (id) => document.getElementById(id);
const escapeHtml = (value) =>
  String(value ?? "").replace(
    /[&<>"']/g,
    (character) =>
      ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;",
      })[character],
  );
const shortHash = (hash) =>
  hash ? `${hash.slice(0, 8)}…${hash.slice(-5)}` : "—";
const units = (value) =>
  Number.isSafeInteger(value) ? value.toLocaleString() : String(value ?? "—");
const validAccount = (value) => /^[a-z0-9_-]{1,64}$/.test(value);
const validTxid = (value) => /^[a-f0-9]{64}$/.test(value);
const state = {
  config: null,
  nodes: [],
  selected: "",
  txid: "",
  refreshing: false,
  powerBusy: false,
  accountVersion: 0,
  actions: new Set(),
};

class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

async function api(path, { method = "GET", body, timeout = 10000 } = {}) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeout);
  try {
    const response = await fetch(path, {
      method,
      headers: {
        "Content-Type": "application/json",
        "X-ChainLedger-Dashboard": "1",
      },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: controller.signal,
      cache: "no-store",
    });
    const data = await response.json();
    if (!response.ok) {
      const detail = Array.isArray(data.detail)
        ? data.detail.map((item) => item.msg).join("; ")
        : data.detail;
      throw new ApiError(
        detail || `Request failed (${response.status})`,
        response.status,
      );
    }
    return data;
  } catch (error) {
    if (error.name === "AbortError")
      throw new ApiError(
        "Request timed out. Refresh to check the actual result.",
        504,
      );
    throw error;
  } finally {
    clearTimeout(timer);
  }
}

function nodePath(name, suffix) {
  return `/dashboard/nodes/${encodeURIComponent(name)}${suffix}`;
}
function feedback(id, message, error = false) {
  $(id).textContent = message;
  $(id).classList.toggle("error", error);
}
function setBadge(id, text, kind = "neutral") {
  $(id).textContent = text;
  $(id).className = `badge ${kind}`;
}
function readSavedTransaction() {
  try {
    const saved = localStorage.getItem("chainledger.transaction");
    return validTxid(saved || "") ? saved : "";
  } catch {
    return "";
  }
}
function trackTransaction(txid) {
  if (state.txid !== txid) {
    $("confirmation-rows").innerHTML = "";
    setBadge("transaction-state", "Checking nodes");
    $("transaction-description").textContent = "Loading this transaction…";
    $("confirmation-note").textContent = "Waiting for node responses.";
  }
  state.txid = txid;
  try {
    localStorage.setItem("chainledger.transaction", txid);
  } catch {}
  $("track-txid").value = txid;
}
function selectNode(name) {
  state.selected = name;
  $("selected-node").value = name;
  renderNodes();
  loadBlocks();
}

function renderNodes() {
  const online = state.nodes.filter((node) => node.reachable);
  const tips = new Map();
  online.forEach((node) =>
    tips.set(node.status.tip_hash, (tips.get(node.status.tip_hash) || 0) + 1),
  );
  const genesis = new Set(online.map((node) => node.status.genesis_hash));
  $("metric-online").textContent =
    `${online.length} / ${state.config.nodes.length}`;
  $("metric-height").textContent = online.length
    ? units(Math.max(...online.map((node) => node.status.height)))
    : "—";
  $("metric-tips").textContent = online.length
    ? `${Math.max(...tips.values())} / ${online.length}`
    : "—";
  $("metric-genesis").textContent = !online.length
    ? "Unavailable"
    : genesis.size === 1
      ? "Matching"
      : "Different";
  $("metric-genesis").style.color = genesis.size > 1 ? "var(--red)" : "";
  setBadge(
    "network-label",
    online.length === state.config.nodes.length
      ? "All nodes reachable"
      : `${online.length} nodes reachable`,
    online.length === state.config.nodes.length ? "good" : "warning",
  );
  const selected = state.nodes.find((node) => node.id === state.selected);
  const status = selected?.reachable ? selected.status : null;
  $("selected-mining").textContent = status
    ? status.mining_enabled
      ? "Automatic"
      : "On request"
    : "Unavailable";
  $("selected-pending").textContent = status
    ? units(status.pending_transactions)
    : "—";
  $("selected-peers").textContent = status ? units(status.active_peers) : "—";
  $("selected-tip").textContent = status?.tip_hash || "Node is unreachable";
  $("mine-button").disabled = !status || state.actions.has("mine");
  $("sync-button").disabled = !status || state.actions.has("sync");
  const activeNode =
    document.activeElement?.closest(".node-card")?.dataset.node;
  $("node-cards").innerHTML = state.nodes
    .map(
      (node) => `
    <button type="button" class="node-card ${node.id === state.selected ? "selected" : ""}" data-node="${escapeHtml(node.id)}" aria-pressed="${node.id === state.selected}">
      <span class="node-card-heading"><span>${escapeHtml(node.id)}</span><i class="legend-dot ${node.reachable ? "" : "offline"}" aria-label="${node.reachable ? "Reachable" : "Unreachable"}"></i></span>
      <span class="node-card-height">${node.reachable ? units(node.status.height) : "—"}<span>${node.reachable ? "height" : "unreachable"}</span></span>
      <code title="${escapeHtml(node.status?.tip_hash || node.error)}">${escapeHtml(node.reachable ? shortHash(node.status.tip_hash) : "Waiting for connection")}</code>
    </button>`,
    )
    .join("");
  if (activeNode)
    [...$("node-cards").children]
      .find((card) => card.dataset.node === activeNode)
      ?.focus({ preventScroll: true });
  renderMap();
}

function renderMap() {
  const nodes = state.nodes;
  const positions = new Map(
    nodes.map((node, index) => {
      const angle = -Math.PI / 2 + (index * 2 * Math.PI) / nodes.length;
      return [
        node.id,
        nodes.length === 1
          ? { x: 380, y: 140 }
          : { x: 380 + Math.cos(angle) * 240, y: 150 + Math.sin(angle) * 97 },
      ];
    }),
  );
  const edges = new Set();
  nodes
    .filter((node) => node.reachable)
    .forEach((node) => {
      (node.peers || [])
        .filter((peer) => peer.alive)
        .forEach((peer) => {
          const target = nodes.find(
            (other) =>
              other.id === peer.node_id ||
              other.id === peer.address.split(":")[0],
          );
          if (target?.reachable && target.id !== node.id)
            edges.add([node.id, target.id].sort().join("|"));
        });
    });
  $("network-map").innerHTML =
    [...edges]
      .map((edge) => {
        const [left, right] = edge.split("|").map((id) => positions.get(id));
        return `<line class="svg-edge" x1="${left.x}" y1="${left.y}" x2="${right.x}" y2="${right.y}"/>`;
      })
      .join("") +
    nodes
      .map((node) => {
        const { x, y } = positions.get(node.id);
        return `<g class="svg-node ${node.reachable ? "" : "unreachable"} ${node.id === state.selected ? "selected" : ""}" data-node="${escapeHtml(node.id)}" transform="translate(${x},${y})" role="button" tabindex="0" aria-label="Inspect ${escapeHtml(node.id)}, ${node.reachable ? `height ${node.status.height}` : "unreachable"}"><circle class="node-halo" r="43"/><circle class="node-core" r="35"/><text class="node-name" text-anchor="middle" y="-2">${escapeHtml(node.id)}</text><text class="node-height" text-anchor="middle" y="15">${node.reachable ? `#${units(node.status.height)}` : "offline"}</text></g>`;
      })
      .join("");
}

async function loadBalance() {
  const version = ++state.accountVersion;
  const sender = $("sender").value.trim();
  const name = $("transfer-node").value;
  if (!validAccount(sender) || !name) {
    $("sender-balance").textContent = "—";
    return;
  }
  try {
    const account = await api(
      nodePath(name, `/accounts/${encodeURIComponent(sender)}`),
    );
    if (version === state.accountVersion)
      $("sender-balance").textContent =
        `${units(account.available_balance)} units`;
  } catch {
    if (version === state.accountVersion)
      $("sender-balance").textContent = "Unavailable";
  }
}

async function loadBlocks() {
  const name = state.selected;
  try {
    const blocks = await api(nodePath(name, "/blocks"));
    if (state.selected !== name) return;
    $("blocks-caption").textContent =
      `Latest blocks on ${name}. Empty blocks also advance the chain.`;
    $("block-strip").innerHTML = [...blocks]
      .reverse()
      .map(
        (block, index) => `
      <button type="button" class="block-card ${index === 0 ? "latest" : ""}" data-height="${Number(block.header.height)}">
        <small>${index === 0 ? "LATEST OBSERVED" : block.header.height === 0 ? "GENESIS" : "BLOCK"}</small>
        <span class="block-height">#${units(block.header.height)}</span><span class="block-count">${block.transactions.length} ${block.transactions.length === 1 ? "transfer" : "transfers"}</span>
        <code>${escapeHtml(shortHash(block.hash))}</code>
      </button>`,
      )
      .join("");
  } catch (error) {
    if (state.selected === name)
      $("block-strip").innerHTML =
        `<p class="helper">${escapeHtml(error.message)}. Select another node to inspect its ledger.</p>`;
  }
}

async function loadTransaction() {
  const txid = state.txid;
  if (!txid) return;
  $("tracking-empty").hidden = true;
  $("tracking-result").hidden = false;
  const results = await Promise.all(
    state.config.nodes.map(async (name) => {
      try {
        return {
          name,
          data: await api(nodePath(name, `/transactions/${txid}`)),
        };
      } catch (error) {
        return { name, error };
      }
    }),
  );
  if (state.txid !== txid) return;
  const confirmed = results.filter(
    (result) => result.data?.status === "confirmed",
  );
  const hashes = new Set(confirmed.map((result) => result.data.block_hash));
  const transaction = results.find((result) => result.data?.transaction)?.data
    .transaction;
  $("transaction-description").textContent = transaction
    ? `${transaction.sender} → ${transaction.recipient} · ${units(transaction.amount)} units · Account nonce ${transaction.nonce}`
    : "Waiting for a node to report this transaction.";
  const allConfirmed = confirmed.length === results.length && hashes.size === 1;
  setBadge(
    "transaction-state",
    allConfirmed
      ? "Confirmed on every node"
      : hashes.size > 1
        ? "Different inclusion blocks"
        : `${confirmed.length} / ${results.length} confirmed`,
    allConfirmed ? "good" : "warning",
  );
  $("confirmation-rows").innerHTML = results
    .map(({ name, data, error }) => {
      const label = error
        ? error.status === 404
          ? "Not seen"
          : "Unavailable"
        : data.status === "confirmed"
          ? "Confirmed"
          : "Pending";
      const kind = error
        ? error.status === 404
          ? "neutral"
          : "offline"
        : data.status === "confirmed"
          ? "good"
          : "warning";
      return `<tr><td>${escapeHtml(name)}</td><td><span class="badge ${kind}">${label}</span></td><td>${data?.height === undefined ? "—" : units(data.height)}</td><td><code title="${escapeHtml(data?.block_hash || error?.message || "Not yet in a block")}">${escapeHtml(shortHash(data?.block_hash))}</code></td></tr>`;
    })
    .join("");
  $("confirmation-note").textContent = allConfirmed
    ? "Every node reports the same inclusion block. Later blocks may continue to change the live tip."
    : hashes.size > 1
      ? "Nodes currently report different inclusion blocks. Keep watching as valid branches converge."
      : "Pending, missing, and unreachable are shown separately. Confirmations can change during a fork.";
}

async function refresh() {
  if (state.refreshing || !state.config) return;
  state.refreshing = true;
  $("refresh-button").disabled = true;
  try {
    const result = await api("/dashboard/nodes");
    state.nodes = result.nodes;
    renderNodes();
    $("connection-error").hidden = true;
    $("live-state").innerHTML = '<span class="dot"></span>Live updates';
    $("live-state").classList.remove("failed");
    $("updated-at").textContent =
      `Updated ${new Date(result.observed_at * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })}`;
    await Promise.allSettled([loadBalance(), loadBlocks(), loadTransaction()]);
  } catch (error) {
    $("connection-error").textContent =
      `The console could not refresh: ${error.message}. Previously displayed values may be out of date.`;
    $("connection-error").hidden = false;
    $("live-state").innerHTML = '<span class="dot"></span>Updates paused';
    $("live-state").classList.add("failed");
  } finally {
    state.refreshing = false;
    $("refresh-button").disabled = false;
  }
}

async function sendTransfer(event) {
  event.preventDefault();
  const amount = Number($("amount").value);
  if (!Number.isSafeInteger(amount) || amount <= 0) {
    feedback(
      "transfer-feedback",
      "Enter a positive whole number within the supported range.",
      true,
    );
    return;
  }
  const button = $("send-button");
  button.disabled = true;
  button.textContent = "Sending…";
  const name = $("transfer-node").value;
  feedback("transfer-feedback", "Submitting to the selected node…");
  try {
    const result = await api(nodePath(name, "/transactions"), {
      method: "POST",
      body: {
        sender: $("sender").value.trim(),
        recipient: $("recipient").value.trim(),
        amount,
      },
    });
    trackTransaction(result.txid);
    feedback(
      "transfer-feedback",
      `${name} reports ${result.status}. Account nonce ${result.transaction.nonce}. Watching all nodes →`,
    );
    await Promise.allSettled([loadTransaction(), loadBalance()]);
    refresh();
  } catch (error) {
    feedback(
      "transfer-feedback",
      `${error.message}${error.status === 409 ? ". Check the available balance and refresh before retrying." : ""}`,
      true,
    );
  } finally {
    button.disabled = false;
    button.innerHTML = 'Send transfer <span aria-hidden="true">↗︎</span>';
  }
}

async function nodeAction(action) {
  const name = state.selected;
  if (state.actions.has(action)) return;
  state.actions.add(action);
  $(`${action}-button`).disabled = true;
  feedback(
    "node-feedback",
    action === "mine"
      ? "Searching for a valid block…"
      : "Requesting synchronization…",
  );
  try {
    const result = await api(nodePath(name, `/${action}`), {
      method: "POST",
      body: {},
      timeout: 60000,
    });
    feedback(
      "node-feedback",
      action === "mine"
        ? `Mined block #${result.block.header.height}. Peers will validate it.`
        : `Sync completed at height ${result.height}.`,
    );
    refresh();
  } catch (error) {
    feedback("node-feedback", error.message, true);
  } finally {
    state.actions.delete(action);
    renderNodes();
  }
}

async function powerAction(action) {
  if (state.powerBusy) return;
  state.powerBusy = true;
  $("stop-button").disabled = $("start-button").disabled = true;
  const name = $("recovery-node").value;
  feedback(
    "power-feedback",
    action === "stop"
      ? `Stopping ${name}…`
      : `Starting ${name}. It will validate its saved ledger and contact peers…`,
  );
  try {
    await api(nodePath(name, "/power"), {
      method: "POST",
      body: { state: action },
      timeout: 60000,
    });
    feedback(
      "power-feedback",
      action === "stop"
        ? `${name} stopped. Submit a transfer through another node, then restart it.`
        : `${name} started. Watch its status and the tracked transfer as it catches up.`,
    );
    refresh();
  } catch (error) {
    feedback("power-feedback", error.message, true);
  } finally {
    state.powerBusy = false;
    $("stop-button").disabled = $("start-button").disabled =
      !state.config.controls;
  }
}

async function showBlock(height) {
  $("block-title").textContent = `Block #${height}`;
  $("block-details").textContent = "Loading…";
  if (!$("block-dialog").open) $("block-dialog").showModal();
  try {
    const block = await api(nodePath(state.selected, `/blocks/${height}`));
    const header = block.header;
    const properties = [
      ["Block hash", block.hash],
      ["Previous hash", header.previous_hash],
      ["Transfers hash", header.transactions_hash],
      ["Mining nonce", header.nonce],
      ["Difficulty", `${header.difficulty} leading zero hex digits`],
      [
        "Timestamp",
        header.timestamp === 0
          ? "Fixed genesis timestamp"
          : new Date(header.timestamp * 1000).toLocaleString(),
      ],
    ];
    $("block-details").innerHTML =
      properties
        .map(
          ([label, value]) =>
            `<div class="block-property"><span>${escapeHtml(label)}</span><code>${escapeHtml(value)}</code></div>`,
        )
        .join("") +
      `<h3 class="block-transactions-title">${block.transactions.length} transfers</h3>` +
      (block.transactions.length
        ? block.transactions
            .map(
              (transaction) =>
                `<div class="block-transaction">${escapeHtml(transaction.sender)} → ${escapeHtml(transaction.recipient)} · ${units(transaction.amount)} units · Nonce ${transaction.nonce}<code>${escapeHtml(transaction.txid)}</code></div>`,
            )
            .join("")
        : '<p class="helper">This block has no transfers. Empty blocks also advance the ledger height.</p>') +
      (Object.keys(block.allocations || {}).length
        ? `<h3 class="block-transactions-title">Starting allocations</h3>${Object.entries(
            block.allocations,
          )
            .map(
              ([account, balance]) =>
                `<div class="block-property"><span>${escapeHtml(account)}</span><strong>${units(balance)} units</strong></div>`,
            )
            .join("")}`
        : "");
  } catch (error) {
    $("block-details").textContent = error.message;
  }
}

async function initialize() {
  try {
    state.config = await api("/dashboard/config");
    state.selected = state.config.selected_node;
    const options = state.config.nodes
      .map(
        (name) =>
          `<option value="${escapeHtml(name)}">${escapeHtml(name)}</option>`,
      )
      .join("");
    ["selected-node", "transfer-node", "recovery-node"].forEach((id) => {
      $(id).innerHTML = options;
    });
    $("selected-node").value = state.selected;
    $("transfer-node").value = state.config.nodes.includes("node2")
      ? "node2"
      : state.selected;
    $("recovery-node").value = state.config.nodes.at(-1);
    $("stop-button").disabled = $("start-button").disabled =
      !state.config.controls;
    setBadge(
      "controls-label",
      state.config.controls
        ? "Local Docker controls enabled"
        : "Node controls unavailable",
      state.config.controls ? "good" : "neutral",
    );
    $("controls-help").textContent = state.config.controls
      ? "These buttons control real Docker containers. Saved ledger data is preserved."
      : "Open the local demo console on port 8080 for stop and restart buttons. Transfers, inspection, mining, and sync work here.";
    if (state.config.nodes.length === 1)
      $("footer-mode").textContent =
        "Single node · Configure dashboard peers to view a network";
    const saved = readSavedTransaction();
    if (saved) trackTransaction(saved);
    await refresh();
    setInterval(() => {
      if (!document.hidden) refresh();
    }, state.config.poll_interval);
  } catch (error) {
    $("connection-error").textContent =
      `Could not initialize the console: ${error.message}. Reload the page to retry.`;
    $("connection-error").hidden = false;
  }
}

$("refresh-button").addEventListener("click", refresh);
$("selected-node").addEventListener("change", (event) =>
  selectNode(event.target.value),
);
$("transfer-form").addEventListener("submit", sendTransfer);
$("transfer-node").addEventListener("change", loadBalance);
$("sender").addEventListener("change", loadBalance);
$("node-cards").addEventListener("click", (event) => {
  const card = event.target.closest("[data-node]");
  if (card) selectNode(card.dataset.node);
});
$("network-map").addEventListener("click", (event) => {
  const node = event.target.closest("[data-node]");
  if (node) selectNode(node.dataset.node);
});
$("network-map").addEventListener("keydown", (event) => {
  const node = event.target.closest("[data-node]");
  if (node && ["Enter", " "].includes(event.key)) {
    event.preventDefault();
    selectNode(node.dataset.node);
  }
});
$("mine-button").addEventListener("click", () => nodeAction("mine"));
$("sync-button").addEventListener("click", () => nodeAction("sync"));
$("stop-button").addEventListener("click", () => powerAction("stop"));
$("start-button").addEventListener("click", () => powerAction("start"));
$("block-strip").addEventListener("click", (event) => {
  const block = event.target.closest("[data-height]");
  if (block) showBlock(Number(block.dataset.height));
});
$("genesis-button").addEventListener("click", () => showBlock(0));
$("close-dialog").addEventListener("click", () => $("block-dialog").close());
$("block-dialog").addEventListener("click", (event) => {
  if (event.target === $("block-dialog")) {
    const rect = $("block-dialog").getBoundingClientRect();
    if (
      event.clientX < rect.left ||
      event.clientX > rect.right ||
      event.clientY < rect.top ||
      event.clientY > rect.bottom
    )
      $("block-dialog").close();
  }
});
$("track-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const txid = $("track-txid").value.trim().toLowerCase();
  if (!validTxid(txid)) {
    feedback(
      "track-feedback",
      "Enter a transaction ID with 64 hexadecimal characters.",
      true,
    );
    return;
  }
  feedback("track-feedback", "");
  trackTransaction(txid);
  loadTransaction();
});
$("copy-txid").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(state.txid);
    feedback("track-feedback", "Transaction ID copied.");
  } catch {
    feedback("track-feedback", "Select the transaction ID above and copy it.");
  }
});
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) refresh();
});
initialize();
