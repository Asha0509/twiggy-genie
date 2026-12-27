// Twiggy Genie page. Plain modules, no build step. Every action goes through /api.

const $ = (sel) => document.querySelector(sel);
const STATUSES = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"];
const STATUS_LABEL = {
  PLACED: "Placed",
  ACCEPTED: "Kitchen accepted",
  PREPARING: "Being cooked",
  OUT_FOR_DELIVERY: "On the way",
  DELIVERED: "Delivered",
  CANCELLED: "Cancelled",
};
const TOOL_LABEL = {
  search_restaurants: "searched",
  get_menu: "read menu",
  add_to_cart: "updated bill",
  view_cart: "checked bill",
  preview_order: "prepared preview",
  place_order: "placed order",
  track_order: "tracked order",
  cancel_order: "cancelled order",
};

let profile = null;
let chatId = null;
let busy = false;
let tracker = null;

async function api(path, options = {}) {
  const res = await fetch(path, {
    ...options,
    headers: { "content-type": "application/json", ...(options.headers || {}) },
  });
  if (res.status === 204) return null;
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw Object.assign(new Error(errorText(body)), { status: res.status, body });
  return body;
}

function errorText(body) {
  if (body.message) return body.message;
  if (Array.isArray(body.detail)) return body.detail.map((d) => d.msg.replace(/^Value error, /, "")).join(". ");
  return body.detail || "Something went wrong.";
}

const rupees = (n) => "₹" + Number(n).toLocaleString("en-IN");
const el = (tag, props = {}, ...kids) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...kids.filter((k) => k !== null && k !== undefined));
  return node;
};
const foodMark = (vegType) => el("span", { className: `mark-food ${vegType || "veg"}`, title: vegType || "" });

// ---------- Signed out ----------

async function fillOptions() {
  if (fillOptions.done) return;
  fillOptions.done = true;
  const { cities, allergens } = await api("/api/options");
  for (const select of document.querySelectorAll("select[name=city]")) {
    select.replaceChildren(...cities.map((c) => el("option", { value: c, textContent: c })));
  }
  for (const box of document.querySelectorAll("fieldset.allergens")) {
    const legend = box.querySelector("legend");
    box.replaceChildren(
      legend,
      ...allergens.map((a) =>
        el("label", {}, el("input", { type: "checkbox", name: "allergens", value: a }), a.replace("_", " ")),
      ),
    );
  }
}

async function showWelcome() {
  $("#boot").hidden = true;
  $("#app").hidden = true;
  $("#welcome").hidden = false;
  await fillOptions();
}

for (const tab of document.querySelectorAll("[data-tab]")) {
  tab.addEventListener("click", () => {
    for (const t of document.querySelectorAll("[data-tab]")) t.setAttribute("aria-selected", t === tab);
    for (const p of document.querySelectorAll("[data-panel]")) p.hidden = p.dataset.panel !== tab.dataset.tab;
    $("#door-error").textContent = "";
  });
}

function formData(form) {
  const data = Object.fromEntries(new FormData(form));
  data.allergens = [...form.querySelectorAll("input[name=allergens]:checked")].map((i) => i.value);
  if ("budget" in data) data.budget = data.budget ? Number(data.budget) : null;
  return data;
}

for (const [id, path] of [["guest", "/api/guest"], ["login", "/api/login"], ["signup", "/api/signup"]]) {
  $("#" + id).addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = event.target.querySelector("button[type=submit]");
    button.disabled = true;
    $("#door-error").textContent = "";
    try {
      await api(path, { method: "POST", body: JSON.stringify(formData(event.target)) });
      await start();
    } catch (err) {
      $("#door-error").textContent = err.message;
    } finally {
      button.disabled = false;
    }
  });
}

// ---------- Signed in ----------

async function start() {
  try {
    profile = await api("/api/me");
  } catch {
    return showWelcome();
  }
  $("#boot").hidden = true;
  $("#welcome").hidden = true;
  $("#app").hidden = false;
  showWho();

  chatId = localStorage.getItem("tg-chat") || newChatId();
  const history = await api(`/api/chat/${chatId}`).catch(() => []);
  $("#log").replaceChildren();
  for (const m of history) {
    if (m.type === "tool") addTool(m);
    else addMessage(m.role === "user" ? "user" : "genie", m.text);
  }
  showStarters(history.length === 0);
  renderBill(await api("/api/cart"));
  try {
    const order = await api("/api/orders/latest");
    if (!["DELIVERED", "CANCELLED"].includes(order.status)) follow(order.order_id);
  } catch {
    /* no orders yet */
  }
  $("#text").focus();
}

function showWho() {
  const limits = [profile.city, profile.diet, ...profile.allergens.map((a) => "no " + a.replace("_", " "))];
  if (profile.budget) limits.push("usually ≤ " + rupees(profile.budget));
  $("#who").textContent = limits.join(" · ");
}

function newChatId() {
  const id = crypto.randomUUID();
  localStorage.setItem("tg-chat", id);
  return id;
}

function greet() {
  const hour = new Date().getHours();
  const part = hour < 5 ? "Up late" : hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";
  const name = profile.name === "Eval user" ? "" : `, ${profile.name.split(" ")[0]}`;
  $("#hello-title").textContent = `${part}${name}.`;
  const avoid = profile.allergens.length ? ` and keep out ${profile.allergens.map((a) => a.replace("_", " ")).join(", ")}` : "";
  $("#hello-text").replaceChildren(
    "Tell me what you feel like. I only pick dishes that are ",
    el("b", { textContent: profile.diet === "nonveg" ? "on your menu" : profile.diet }),
    `${avoid}, and nothing is ordered until you say yes.`,
  );
}

function showStarters(show) {
  const box = $("#starters");
  box.hidden = !show;
  $("#hello").hidden = !show;
  if (!show) return;
  greet();
  const hour = new Date().getHours();
  const meal = hour < 5 ? "a late-night bite" : hour < 11 ? "breakfast" : hour < 16 ? "lunch" : hour < 19 ? "an evening snack" : "dinner";
  const ideas = [
    `Something spicy for ${meal}, under ₹300`,
    profile.diet === "jain" ? "A light Jain lunch" : "Surprise me",
    "Kuch meetha, 200 se kam",
    "My usual, please",
  ];
  box.replaceChildren(
    ...ideas.map((text) => el("button", { type: "button", textContent: text, onclick: () => send(text) })),
  );
}

// Models write **bold**, *italic* and `code`; show them plainly. Built from text nodes,
// never innerHTML, so a reply cannot inject markup.
function showText(node, text) {
  const parts = text.replace(/`([^`\n]+)`/g, "$1").split(/(\*\*.+?\*\*|\*[^*\s][^*\n]*\*)/g);
  node.replaceChildren(
    ...parts.map((p) =>
      p.length > 4 && p.startsWith("**") && p.endsWith("**")
        ? el("b", { textContent: p.slice(2, -2) })
        : p.length > 2 && p.startsWith("*") && p.endsWith("*")
          ? el("i", { textContent: p.slice(1, -1) })
          : p,
    ),
  );
}

function addMessage(who, text) {
  const node = el("li", { className: `msg ${who}` });
  showText(node, text);
  $("#log").append(node);
  node.scrollIntoView({ block: "end" });
  return node;
}

function argsText(args) {
  // Short and readable: long values such as confirmation IDs add nothing to the note.
  return Object.entries(args)
    .filter(([k, v]) => k !== "confirmation_id" && v !== null && v !== "" && v !== false && !(Array.isArray(v) && !v.length))
    .map(([k, v]) => `${k}=${String(Array.isArray(v) ? v.join("+") : v).slice(0, 24)}`)
    .join(" ");
}

function toolWhy(event) {
  if (event.ok) {
    const r = event.result;
    if (event.name === "search_restaurants") return `${r.restaurants.length} found`;
    if (event.name === "preview_order") return `${rupees(r.total)} · ${r.eta_minutes} min`;
    if (event.name === "place_order") return r.status === "PLACED" ? "order placed" : "needs a second yes";
    return "";
  }
  const match = String(event.result).match(/"code":\s*"([A-Z_]+)"/);
  return match ? match[1].toLowerCase().replaceAll("_", " ") : String(event.result).slice(0, 60);
}

function addTool(event) {
  const detail = el(
    "details",
    { className: `tool ${event.ok ? "ok" : "no"}` },
    el(
      "summary",
      {},
      el("span", { className: "mark", textContent: event.ok ? "✓ " : "✕ " }),
      el("span", { className: "name", textContent: TOOL_LABEL[event.name] || event.name }),
      " ",
      argsText(event.args),
      el("span", { className: "why", textContent: toolWhy(event) ? ` — ${toolWhy(event)}` : "" }),
    ),
    el("pre", {
      textContent: `${event.name}(${JSON.stringify(event.args)})\n\n` +
        (typeof event.result === "string" ? event.result : JSON.stringify(event.result, null, 1)),
    }),
  );
  const item = el("li", {}, detail);
  if (event.ok && event.name === "search_restaurants" && event.result.restaurants.length) {
    item.append(dishCards(event.result.restaurants.slice(0, 3)));
  }
  $("#log").append(item);
  item.scrollIntoView({ block: "end" });
}

// What a search found, as menu cards. "Add" asks Genie, so the same rules and the same yes apply.
function dishCards(restaurants) {
  const spice = (n) => el("span", { className: "spice", title: `spice ${n} of 5`, textContent: "●".repeat(n) + "○".repeat(5 - n) });
  return el(
    "div",
    { className: "cards" },
    ...restaurants.map((r) =>
      el(
        "section",
        { className: "card" },
        el("header", {}, el("b", { textContent: r.name }), el("span", { textContent: `${r.cuisine} · ★ ${r.rating} · ${r.eta_minutes} min` })),
        r.why ? el("p", { className: "card-why", textContent: r.why }) : null,
        el(
          "ul",
          {},
          ...r.dishes.map((d) =>
            el(
              "li",
              {},
              foodMark(d.veg_type),
              el("span", { className: "dish" }, d.name, el("small", { textContent: d.allergens.length ? `contains ${d.allergens.join(", ").replaceAll("_", " ")}` : "no listed allergens" })),
              spice(d.spice_level),
              el("span", { className: "price", textContent: rupees(d.price) }),
              el("button", {
                type: "button",
                className: "add",
                textContent: "Add",
                "aria-label": `Add ${d.name}`,
                onclick: () => send(`Add one ${d.name} from ${r.name} (${d.id})`),
              }),
            ),
          ),
        ),
      ),
    ),
  );
}

async function send(text) {
  text = text.trim();
  if (!text || busy) return;
  busy = true;
  $(".send").disabled = true;
  $("#text").value = "";
  autosize();
  showStarters(false);
  addMessage("user", text);
  let reply = addMessage("genie", "");
  reply.classList.add("thinking");
  let full = "";

  try {
    const res = await fetch("/api/chat", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ chat_id: chatId, message: text }),
    });
    if (res.status === 401) return showWelcome();
    if (!res.ok) throw new Error(errorText(await res.json().catch(() => ({}))));
    const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
    let buffer = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += value;
      const parts = buffer.split("\n\n");
      buffer = parts.pop();
      for (const part of parts) {
        if (!part.startsWith("data: ")) continue;
        const event = JSON.parse(part.slice(6));
        if (event.type === "text") {
          full += event.text;
          showText(reply, full);
        } else if (event.type === "tool") {
          // Each tool note sits between the reply before it and the reply after it.
          reply.classList.remove("thinking");
          if (!full) reply.remove();
          addTool(event);
          reply = addMessage("genie", "");
          reply.classList.add("thinking");
          full = "";
          if (event.ok && event.name === "place_order" && event.result.status === "PLACED") {
            follow(event.result.order.order_id);
          }
          if (event.ok && event.name === "cancel_order") follow(event.result.order_id);
        } else if (event.type === "cart") {
          renderBill(event.cart);
        }
        reply.scrollIntoView({ block: "end" });
      }
    }
  } catch (err) {
    full = "I couldn't reach the kitchen just now. " + err.message;
    reply.textContent = full;
  } finally {
    reply.classList.remove("thinking");
    if (!full) reply.remove();
    else if ($("#speak").checked) speak(full);
    busy = false;
    $(".send").disabled = false;
    $("#text").focus();
  }
}

let lastOrder = null;
let lastCart = { items: [], total: 0 };

// The bill shows the cart; once it is empty, it shows the latest order with a stamp.
function renderBill(cart) {
  lastCart = cart;
  const showOrder = !(cart.items || []).length && lastOrder;
  const view = showOrder ? lastOrder : cart;
  const items = view.items || [];
  $(".bill").classList.toggle("paid", Boolean(showOrder));
  $(".bill").dataset.stamp = showOrder ? STATUS_LABEL[lastOrder.status].toUpperCase() : "";
  $("#bill-rest").textContent = view.restaurant_name || "Your bill is empty";
  $("#bill-items").replaceChildren(
    ...(items.length
      ? items.map((i) =>
          el(
            "li",
            {},
            el("span", { className: "qty", textContent: `${i.quantity}×` }),
            el("span", {}, foodMark(i.veg_type), i.name),
            el("span", { className: "price", textContent: rupees(i.price * i.quantity) }),
          ),
        )
      : [el("li", {}, el("span", { className: "empty", textContent: "Ask Genie for something and it lands here." }))]),
  );
  $("#bill-sum").hidden = !items.length;
  $("#bill-total").textContent = rupees(view.total);
  $("#bill-eta").textContent = showOrder ? STATUS_LABEL[lastOrder.status] : view.eta_minutes ? `${view.eta_minutes} min` : "";
  $("#bill-sum div:last-child dt").textContent = showOrder ? "Status" : "Arrives in";
  const count = (cart.items || []).length;
  $("#handle-total").textContent = count ? `${rupees(cart.total)} · ${count} item${count > 1 ? "s" : ""}` : showOrder ? STATUS_LABEL[lastOrder.status] : "empty";
}

// Live tracking (G3): the server pushes each status change.
function follow(orderId) {
  tracker?.close();
  tracker = new EventSource(`/api/orders/${orderId}/events`);
  tracker.onmessage = (msg) => {
    const event = JSON.parse(msg.data);
    if (event.type === "order") renderOrder(event.order);
  };
  tracker.onerror = () => {
    // Closed by the server once the order ends; otherwise the browser retries by itself.
    if (tracker.readyState === EventSource.CLOSED) tracker = null;
  };
}

function renderOrder(order) {
  lastOrder = order;
  renderBill(lastCart);
  $("#track").hidden = false;
  $("#track-id").textContent = "#" + order.order_id.slice(0, 8);
  const reached = Object.fromEntries(order.timeline.map((t) => [t.status, t.at]));
  const steps = order.status === "CANCELLED" ? [...Object.keys(reached), "CANCELLED"] : STATUSES;
  $("#track-steps").replaceChildren(
    ...steps.map((s) => {
      const at = reached[s];
      const cls = s === order.status ? "now" : at ? "done" : "";
      return el(
        "li",
        { className: cls },
        STATUS_LABEL[s],
        at ? el("time", { textContent: new Date(at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) }) : null,
      );
    }),
  );
  const ends = new Date(new Date(order.placed_at).getTime() + order.eta_minutes * 60000);
  $("#track-eta").textContent =
    order.status === "DELIVERED" ? "Enjoy your meal." :
    order.status === "CANCELLED" ? "Nothing will be charged." :
    `${rupees(order.total)} · expected by ${ends.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}`;
  $("#track .cancel")?.remove();
  if (["PLACED", "ACCEPTED"].includes(order.status)) {
    $("#track").append(
      el("button", {
        className: "ghost cancel",
        textContent: "Cancel order",
        onclick: async (e) => {
          e.target.disabled = true;
          try {
            renderOrder(await api(`/api/orders/${order.order_id}/cancel`, { method: "POST" }));
          } catch (err) {
            e.target.replaceWith(el("p", { className: "error", textContent: err.message }));
          }
        },
      }),
    );
  }
}

// ---------- Composer, voice, sheet ----------

function autosize() {
  const t = $("#text");
  t.style.height = "auto";
  t.style.height = Math.min(t.scrollHeight, 144) + "px";
}
$("#text").addEventListener("input", autosize);
$("#text").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    send($("#text").value);
  }
});
$("#composer").addEventListener("submit", (e) => {
  e.preventDefault();
  send($("#text").value);
});

// Voice (B2): speech fills the same box, so the same yes is still needed. Text always works.
const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
if (Recognition) {
  const mic = $("#mic");
  mic.hidden = false;
  let rec = null;
  mic.addEventListener("click", () => {
    if (rec) return rec.stop();
    rec = new Recognition();
    rec.lang = "en-IN";
    rec.interimResults = true;
    rec.onresult = (e) => {
      $("#text").value = [...e.results].map((r) => r[0].transcript).join(" ");
      autosize();
    };
    rec.onerror = (e) => {
      if (e.error === "not-allowed" || e.error === "service-not-allowed") {
        $("#text").placeholder = "Microphone is blocked. Allow it in the address bar, or type.";
      }
    };
    rec.onend = () => {
      mic.classList.remove("on");
      rec = null;
      $("#text").focus();
    };
    mic.classList.add("on");
    rec.start();
  });
}

function speak(text) {
  if (!window.speechSynthesis) return;
  const u = new SpeechSynthesisUtterance(text.replace(/[*`]/g, "").replaceAll("₹", "rupees "));
  u.lang = "en-IN";
  speechSynthesis.cancel();
  speechSynthesis.speak(u);
}
$("#speak").checked = localStorage.getItem("tg-speak") === "1";
$("#speak").addEventListener("change", (e) => localStorage.setItem("tg-speak", e.target.checked ? "1" : "0"));

$("#sheet-handle").addEventListener("click", () => {
  const open = $("#side").classList.toggle("open");
  $("#sheet-handle").setAttribute("aria-expanded", open);
});

$("#new-chat").addEventListener("click", () => {
  chatId = newChatId();
  $("#log").replaceChildren();
  showStarters(true);
  $("#text").focus();
});

// Order history (G2): "Order again" asks Genie, so menus, rules and the yes are checked afresh.
$("#show-orders").addEventListener("click", async () => {
  const list = $("#orders-list");
  list.replaceChildren(el("li", { className: "empty", textContent: "Loading…" }));
  $("#orders-dialog").showModal();
  try {
    const past = await api("/api/orders");
    list.replaceChildren(
      ...(past.length
        ? past.map((o) =>
            el(
              "li",
              {},
              el(
                "header",
                {},
                el("b", { textContent: o.restaurant_name }),
                el("span", { className: `status ${o.status.toLowerCase()}`, textContent: STATUS_LABEL[o.status] }),
              ),
              el("p", {
                className: "when",
                textContent: `${new Date(o.placed_at).toLocaleString([], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })} · ${rupees(o.total)}`,
              }),
              el("p", { className: "what", textContent: o.items.map((i) => `${i.quantity}× ${i.name}`).join(", ") }),
              el("button", {
                type: "button",
                className: "add",
                textContent: "Order again",
                onclick: () => {
                  $("#orders-dialog").close();
                  const lines = o.items.map((i) => `${i.quantity}× ${i.name} (${i.dish_id})`).join(", ");
                  send(`Order again from ${o.restaurant_name}: ${lines}`);
                },
              }),
            ),
          )
        : [el("li", { className: "empty", textContent: "No orders yet. Your first one will show up here." })]),
    );
  } catch (err) {
    list.replaceChildren(el("li", { className: "error", textContent: err.message }));
  }
});
$("#orders-close").addEventListener("click", () => $("#orders-dialog").close());

$("#edit-profile").addEventListener("click", async () => {
  await fillOptions();
  const form = $("#profile");
  form.address.value = profile.address;
  form.city.value = profile.city;
  form.diet.value = profile.diet;
  for (const box of form.querySelectorAll("input[name=allergens]")) box.checked = profile.allergens.includes(box.value);
  form.budget.value = profile.budget ?? "";
  $("#profile-error").textContent = "";
  $("#profile-dialog").showModal();
});
$("#profile-cancel").addEventListener("click", () => $("#profile-dialog").close());
$("#profile").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    profile = await api("/api/me", { method: "PATCH", body: JSON.stringify(formData(event.target)) });
    showWho();
    $("#profile-dialog").close();
  } catch (err) {
    $("#profile-error").textContent = err.message;
  }
});

$("#logout").addEventListener("click", async () => {
  await api("/api/logout", { method: "POST" }).catch(() => {});
  localStorage.removeItem("tg-chat");
  tracker?.close();
  showWelcome();
});

start();
