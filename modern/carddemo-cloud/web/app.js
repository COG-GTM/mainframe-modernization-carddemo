"use strict";
// Renders the server's view of each BMS screen; all session state (COMMAREA, transaction)
// stays on the server. DOM is built with textContent only, never innerHTML.
(function () {
  const $ = (id) => document.getElementById(id);
  let view = null;
  let busy = false;

  function el(tag, attrs, text) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === false || v === null || v === undefined) continue;
      node.setAttribute(k, v === true ? "" : String(v));
    }
    if (text !== undefined) node.textContent = text;
    return node;
  }

  async function call(path, body) {
    const res = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      body: JSON.stringify(body || {}),
    });
    const data = await res.json().catch(() => ({}));
    if (res.status === 409 && data.kind === "superseded") return render({ kind: "failure", message: data.message });
    if (res.status === 409) return start("Your session expired. Sign on again.");
    if (!res.ok) {
      return render({ kind: "failure", message: data.detail ? String(data.detail) : "The request failed (HTTP " + res.status + ")." });
    }
    render(data);
  }

  function start(note) {
    return call("/api/terminal/start").then(() => { if (note) $("info").textContent = note; });
  }

  function fieldsToSend() {
    const out = {};
    document.querySelectorAll("#screen input[data-field]").forEach((input) => {
      const held = input.dataset.mdt === "1" && input.type !== "password";
      if (input.value !== input.dataset.original || held) {
        out[input.dataset.field] = input.value;
      }
    });
    return out;
  }

  function send(aid) {
    if (busy || !view) return;
    if (view.kind !== "map") return start();
    const key = (view.keys || []).find((k) => k.aid === aid);
    if (key && key.disabled) return;
    busy = true;
    call("/api/terminal/input", { aid: aid, fields: fieldsToSend(), screen: view.screen }).finally(() => { busy = false; });
  }

  function isArt(text) { return /^[|+%]/.test(text.trim()); }

  function renderField(item, errorText) {
    const id = "f-" + item.name;
    if (!item.input) {
      return el("span", { class: "val" + (item.bright ? " bright" : ""), id: id, "data-name": item.name }, item.value);
    }
    const invalid = errorText && view.cursor === item.name;
    const input = el("input", {
      type: item.secret ? "password" : "text",
      id: id,
      name: item.name,
      "data-field": item.name,
      "data-original": item.value,
      "data-mdt": item.mdt ? "1" : "0",
      maxlength: item.length,
      size: Math.max(item.length, 2),
      inputmode: item.numeric ? "numeric" : false,
      autocomplete: item.secret ? "current-password" : (item.name === "USERID" ? "username" : "off"),
      "aria-invalid": invalid ? "true" : false,
      "aria-describedby": invalid ? "error" : false,
    });
    input.value = item.value;
    return input;
  }

  function renderRows(rows, errorText) {
    const box = $("rows");
    box.replaceChildren();
    for (const line of rows) {
      const row = el("div", { class: "row" });
      line.forEach((item, i) => {
        if (item.kind === "literal") {
          const next = line[i + 1];
          if (next && next.kind === "field" && next.input && /[A-Za-z]/.test(item.text) && next.label === item.text.trim().replace(/[\s:.]+$/, "")) {
            row.appendChild(el("label", { class: "lit", for: "f-" + next.name }, item.text.trim()));
          } else {
            const art = isArt(item.text);
            row.appendChild(el("span", { class: "lit" + (art ? " lit-art" : ""), "aria-hidden": art ? "true" : false }, item.text));
          }
        } else {
          const node = renderField(item, errorText);
          const prev = line[i - 1];
          const labelled = prev && prev.kind === "literal" && /[A-Za-z]/.test(prev.text) && item.label === prev.text.trim().replace(/[\s:.]+$/, "");
          if (item.input && !labelled) node.setAttribute("aria-label", item.label);
          row.appendChild(node);
        }
      });
      box.appendChild(row);
    }
  }

  function renderTable(table, errorText) {
    const wrap = $("table-wrap");
    wrap.replaceChildren();
    if (!table) return;
    const rows = table.rows.filter((cells) => cells.some((c) => !c.input && c.value.trim()));
    if (!rows.length) {
      const msg = (view.messages.error || view.messages.info || "No records to show.");
      wrap.appendChild(el("p", { class: "empty", role: "status" }, "No records on this page. " + msg));
      return;
    }
    const t = el("table");
    t.appendChild(el("caption", {}, view.title + (view.pager ? ", page " + view.pager.page : "") + " (" + rows.length + " rows on this page)"));
    const head = el("tr");
    table.columns.forEach((c) => head.appendChild(el("th", { scope: "col" }, c.trim() || "Select")));
    t.appendChild(el("thead")).appendChild(head);
    const body = el("tbody");
    for (const cells of rows) {
      const tr = el("tr");
      cells.forEach((c) => {
        const td = el("td");
        if (c.input) {
          const input = renderField(c, errorText);
          input.setAttribute("aria-label", c.label);
          td.appendChild(input);
        } else {
          td.textContent = c.value;
        }
        tr.appendChild(td);
      });
      body.appendChild(tr);
    }
    t.appendChild(body);
    wrap.appendChild(t);
  }

  function renderKeys(keys) {
    const box = $("keys");
    box.replaceChildren();
    for (const k of keys) {
      const label = k.aid === "ENTER" ? "Enter" : "F" + k.aid.slice(2);
      const b = el("button", { type: k.aid === "ENTER" ? "submit" : "button", class: k.aid === "ENTER" ? "primary" : false,
        "data-aid": k.aid, disabled: !!k.disabled, "aria-keyshortcuts": label === "Enter" ? "Enter" : label });
      b.appendChild(el("span", { class: "key" }, label));
      b.appendChild(document.createTextNode(k.label));
      if (k.aid !== "ENTER") b.addEventListener("click", () => send(k.aid));
      box.appendChild(b);
    }
  }

  function renderPager(pager) {
    const box = $("pager");
    box.replaceChildren();
    box.hidden = !pager;
    if (!pager) return;
    box.appendChild(el("span", {}, "Page " + pager.page));
    box.appendChild(el("span", {}, pager.has_next ? "More records follow" : "Last page"));
  }

  function setMessages(messages) {
    const err = $("error"), info = $("info");
    const success = messages.error && messages.error_color === "green";
    err.hidden = !messages.error || success;
    err.textContent = success ? "" : messages.error;
    info.className = "message " + (success ? "message-success" : "message-info");
    info.textContent = success ? messages.error : messages.info;
  }

  function render(data) {
    view = data;
    const who = $("who");
    who.hidden = !data.signed_on;
    who.textContent = data.signed_on ? "Signed on as " + data.user : "";
    $("rows").replaceChildren();
    $("table-wrap").replaceChildren();
    $("pager").hidden = true;
    $("input-note").hidden = true;
    if (data.kind !== "map") {
      $("meta").hidden = true;
      const title = data.kind === "text" ? "Session ended" : data.kind === "abend" ? "Transaction ended abnormally" : "Something went wrong";
      $("title").textContent = title;
      setMessages({ error: data.kind === "text" ? "" : data.message || "", info: "" });
      if (data.kind === "text") $("rows").appendChild(el("p", { class: "text-screen" }, (data.texts || []).join("\n").trim()));
      renderKeys([{ aid: "ENTER", label: "Sign on again" }]);
      $("title").focus();
      document.title = title + " - CardDemo";
      return;
    }
    $("meta").hidden = false;
    $("meta-tran").textContent = data.header.trnname || data.transid || "";
    $("meta-prog").textContent = data.header.pgmname || data.program;
    $("meta-date").textContent = data.header.curdate || "";
    $("meta-time").textContent = data.header.curtime || "";
    $("title").textContent = data.title;
    document.title = data.title + " - CardDemo";
    setMessages(data.messages);
    const errorText = data.messages.error && data.messages.error_color !== "green" ? data.messages.error : "";
    renderRows(data.rows, errorText);
    renderTable(data.table, errorText);
    renderPager(data.pager);
    renderKeys(data.keys);
    $("input-note").hidden = !document.querySelector("#screen input[data-field]");
    $("announce").textContent = "Showing " + data.title;
    const target = data.cursor && document.getElementById("f-" + data.cursor);
    const firstInput = document.querySelector("#screen input[data-field]");
    (target && target.tagName === "INPUT" ? target : firstInput || $("title")).focus();
  }

  $("screen").addEventListener("submit", (e) => {
    e.preventDefault();
    if (!view || view.kind !== "map") return start();
    send("ENTER");
  });
  document.addEventListener("keydown", (e) => {
    // like a 3270, every PF key reaches the program, listed on the screen or not
    const m = /^F([1-9]|1[0-2])$/.exec(e.key);
    if (!m || e.shiftKey || e.ctrlKey || e.altKey || e.metaKey) return;
    if (!view || view.kind !== "map") return;
    const aid = "PF" + m[1];
    e.preventDefault();
    send(aid);
  });
  start();
})();
