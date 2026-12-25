/* DPR Trace console — command palette (Ctrl/⌘+K, or "/").
 * getItems() returns [{group, label, hint, run}] built from the current run. */
import { h } from "./common.js";

export function initPalette(getItems) {
  let wrap = null;
  const open = () => {
    if (wrap) return;
    const items = getItems();
    let sel = 0;
    let shown = items;
    const input = h("input", { type: "text", class: "pal-in", placeholder: "Search views, findings and actions…", "aria-label": "Command palette" });
    const list = h("div", { class: "pal-list", role: "listbox" });
    const close = () => { wrap?.remove(); wrap = null; };
    const draw = () => {
      list.innerHTML = "";
      let group = null;
      shown.slice(0, 60).forEach((it, i) => {
        if (it.group !== group) { group = it.group; list.append(h("div", { class: "pal-g" }, group)); }
        list.append(h("div", {
          class: `pal-it${i === sel ? " on" : ""}`, role: "option",
          onmousemove: () => { if (sel !== i) { sel = i; draw(); } },
          onclick: () => { close(); it.run(); },
        }, h("span", {}, it.label), it.hint ? h("span", { class: "pal-h" }, it.hint) : null));
      });
      if (!shown.length) list.append(h("div", { class: "pal-g" }, "No match"));
      list.querySelector(".on")?.scrollIntoView({ block: "nearest" });
    };
    input.oninput = () => {
      const terms = input.value.toLowerCase().split(/\s+/).filter(Boolean);
      shown = items.filter((it) => {
        const hay = `${it.group} ${it.label} ${it.hint || ""}`.toLowerCase();
        return terms.every((t) => hay.includes(t));
      });
      sel = 0;
      draw();
    };
    input.onkeydown = (e) => {
      if (e.key === "ArrowDown") { sel = Math.min(shown.length - 1, sel + 1); draw(); e.preventDefault(); }
      else if (e.key === "ArrowUp") { sel = Math.max(0, sel - 1); draw(); e.preventDefault(); }
      else if (e.key === "Enter" && shown[sel]) { const it = shown[sel]; close(); it.run(); }
      else if (e.key === "Escape") close();
    };
    wrap = h("div", { class: "pal-wrap", onclick: (e) => { if (e.target === wrap) close(); } },
      h("div", { class: "pal" }, input, list,
        h("div", { class: "pal-f" }, "↑↓ navigate · ↵ open · esc close")));
    document.body.append(wrap);
    draw();
    input.focus();
  };
  document.addEventListener("keydown", (e) => {
    const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName || "");
    if ((e.key === "k" || e.key === "K") && (e.ctrlKey || e.metaKey)) { e.preventDefault(); wrap ? (wrap.remove(), wrap = null) : open(); }
    else if (e.key === "/" && !typing && !wrap) { e.preventDefault(); open(); }
  });
  return { open };
}
