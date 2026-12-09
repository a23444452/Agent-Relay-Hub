// Role terminals in two groups: the dev team (label dev-role=<role>) and the relay chat members
// (label relay-role=<role>). Show each in a tab, jump to it, or park it again.
// props: {compact: true} for the sidebar block; {menu: {key, address}} for a row's right-click popup.

import { View, div } from "gpui-kit";
import { v_flex, h_flex } from "gpui-base";
import { terminals, panes, spaces, run, theme, props, shared, setShared, openOverlay, closeOverlay, nextCommand, checking } from "herdr";

// Relay roles (also the 1-4 keys); the dev team adds the analyst, which has no relay token.
const ROLES = ["lead", "reviewer", "worker", "scout"];
const GROUPS = [
  { key: "dev-role", title: "開發團隊", roles: [...ROLES, "analyst"], bySpace: true },
  { key: "relay-role", title: "Relay 角色", roles: ROLES },
];
const RELAY = "relay-role";
// The sidebar block's id in layouts/minimalistic.json; its height follows what is unfolded.
const BLOCK_ID = "relay-roles";
const FOLDS = "relay-roles.folds";
const ROW = 26;
const STATUS = { working: "工作中", blocked: "等你回應", done: "完成", idle: "閒置" };

function roleTerminals(key) {
  const roles = GROUPS.find((g) => g.key === key)?.roles ?? ROLES;
  return terminals()
    .filter((t) => roles.includes(t.labels?.[key]) && t.state === "live")
    .sort((a, b) => roles.indexOf(a.labels[key]) - roles.indexOf(b.labels[key]));
}

// A terminal's space id as spaces() spells it: herdr.space is local to the terminal's machine,
// so a remote terminal ("mac/t16") gets its machine's prefix ("mac/sp…").
function spaceId(term) {
  const id = term.labels?.["herdr.space"];
  if (typeof id !== "string" || id === "") return null;
  const slash = term.address.indexOf("/");
  return slash === -1 ? id : `${term.address.slice(0, slash)}/${id}`;
}

// The space a terminal belongs to: its space's name, else the first part of its
// `where` label ("<space> / <tab>"), which background terminals have too.
function spaceOf(term) {
  const id = spaceId(term);
  const named = id ? spaces().find((s) => s.id === id)?.name : null;
  if (named) return named;
  const where = term.labels?.where;
  return typeof where === "string" ? where.split(" / ")[0] : "";
}

// Terminals of one group split by space, in the sidebar's space order (unknown spaces last, by name).
function bySpace(list) {
  const order = new Map(spaces().map((s, i) => [s.id, i]));
  const groups = new Map();
  for (const term of list) {
    const name = spaceOf(term);
    const id = spaceId(term);
    const slash = term.address.indexOf("/");
    const k = id ?? `name:${slash === -1 ? "" : term.address.slice(0, slash)}/${name}`;
    if (!groups.has(k)) groups.set(k, { key: k, name, rank: order.get(id) ?? Infinity, terms: [] });
    groups.get(k).terms.push(term);
  }
  return [...groups.values()].sort((a, b) => a.rank - b.rank || a.name.localeCompare(b.name));
}

function hasPane(address) {
  return panes().some((p) => p.terminal === address);
}

function statusColor(t, status) {
  return { working: t.working, blocked: t.blocked, done: t.done, idle: t.idle }[status] ?? t.unknown;
}

function button(id, label, t, onClick) {
  return div().id(id).px(8).py(2).rounded(4).border(1).border_color(t.border)
    .text_size(12).hover((s) => s.bg(t.hover))
    .on_click((_e, cx) => { onClick(); cx.notify(); })
    .child(label);
}

// Show a terminal: go to its pane, or give it a tab first when it has none.
function showTerminal(address) {
  if (hasPane(address)) run("pane.focus", { terminal: address });
  else run("terminal.keep", { terminal: address, place: "tab" });
}

// Jump to a relay role and close the overlay this copy is shown in, if any.
function jumpTo(role) {
  const term = roleTerminals(RELAY).find((x) => x.labels[RELAY] === role);
  if (!term) return;
  showTerminal(term.address);
  const overlay = props()?.overlay;
  if (overlay != null) closeOverlay(overlay);
}

function folds() {
  const f = shared(FOLDS);
  return f && typeof f === "object" ? f : {};
}

function toggleFold(key) {
  const f = folds();
  setShared(FOLDS, { ...f, [key]: !f[key] });
}

// Height of the sidebar block: a header per group with terminals, plus its rows (and one line
// per space for a group split by space) when unfolded.
function compactHeight() {
  const f = folds();
  const rows = GROUPS.reduce((sum, g) => {
    const list = roleTerminals(g.key);
    if (list.length === 0) return sum;
    if (f[g.key]) return sum + 1;
    return sum + 1 + list.length + (g.bySpace ? bySpace(list).length : 0);
  }, 0);
  return Math.max(rows, 1) * ROW + 8;
}

function openMenu(key, address) {
  openOverlay({ mod: "relay-roles", kind: "popup", width: 220, height: 120, props: { menu: { key, address } } });
}

export default class RelayRoles extends View {
  init(_props, cx) {
    this.h = cx.focus_handle();
    if (checking() || props()?.menu) return;
    if (props()?.compact) {
      // Keep the block as tall as its content when groups fold or terminals come and go.
      cx.spawn(async (cx) => {
        for (;;) {
          this.fit();
          await cx.sleep(3000);
        }
      });
      return;
    }
    // Shown as an overlay: take the keyboard after the first frame, so 1-4 reach this panel.
    if (props()?.overlay != null) {
      cx.spawn(async (cx) => { await cx.sleep(0); this.h.focus(); });
    }
    cx.spawn(async (cx) => {
      for (;;) {
        const c = await nextCommand();
        if (c === "focus") this.h.focus();
        else if (typeof c === "string" && c.startsWith("show-")) jumpTo(c.slice(5));
        cx.notify();
      }
    });
  }

  fit() {
    const px = compactHeight();
    if (px === this.px) return;
    this.px = px;
    run("layout.resize", { id: BLOCK_ID, px });
  }

  // Digits 1-4 with no modifier jump to that relay role; everything else passes on.
  onKey(e, cx) {
    const m = e.modifiers ?? {};
    if (m.control || m.alt || m.platform || m.shift || m.function) return;
    const role = ROLES[Number(e.key) - 1];
    if (!role) return;
    cx.stop_propagation();
    jumpTo(role);
    cx.notify();
  }

  row(key, term, t, showSpace = true) {
    const role = term.labels[key];
    const status = term.status ?? "unknown";
    const addr = term.address;
    const actions = hasPane(addr)
      ? [button(`go-${addr}`, "前往", t, () => run("pane.focus", { terminal: addr })),
         button(`park-${addr}`, "收回背景", t, () => run("terminal.park", { terminal: addr }))]
      : [button(`keep-${addr}`, "開成分頁", t, () => run("terminal.keep", { terminal: addr, place: "tab" }))];
    const num = key === RELAY ? String(ROLES.indexOf(role) + 1) : "";
    return h_flex().id(`row-${addr}`).gap(10).px(10).py(6).items_center().rounded(4)
      .hover((s) => s.bg(t.raised))
      .on_mouse_down("right", () => openMenu(key, addr))
      .child(div().w(8).h(8).rounded(4).bg(statusColor(t, status)))
      .child(div().w(16).text_color(t.dim).child(num))
      .child(div().w(72).font_semibold().child(role))
      .child(div().w(44).text_color(t.muted).child(addr))
      .when(showSpace, (el) => el.child(div().w(120).truncate().text_color(t.muted).child(spaceOf(term))))
      .child(div().flex_1().truncate().text_color(t.dim).child(`${term.name ?? ""} · ${STATUS[status] ?? status}`))
      .child(h_flex().gap(6).children(actions));
  }

  // One line per role for a narrow sidebar block: click to jump, right-click for more.
  compactRow(key, term, t, showSpace = true) {
    const status = term.status ?? "unknown";
    const addr = term.address;
    return h_flex().id(`mini-${addr}`).h(26).flex_none().px(8).gap(8).items_center().rounded(7)
      .cursor_pointer().hover((s) => s.bg(t.hover))
      .on_click((_e, cx) => { showTerminal(addr); cx.notify(); })
      .on_mouse_down("right", () => openMenu(key, addr))
      .child(div().w(7).h(7).flex_none().rounded(4).bg(statusColor(t, status)))
      .child(div().flex_none().child(term.labels[key]))
      .child(div().flex_1().min_w(0).truncate().text_size(11).text_color(t.muted).child(showSpace ? spaceOf(term) : ""))
      .child(div().flex_none().text_size(11).text_color(t.dim).child(STATUS[status] ?? status));
  }

  renderCompact(t) {
    const f = folds();
    const sections = GROUPS.flatMap((g) => {
      const list = roleTerminals(g.key);
      if (list.length === 0) return [];
      const folded = Boolean(f[g.key]);
      const head = h_flex().id(`head-${g.key}`).h(ROW).flex_none().px(8).gap(6).items_center().rounded(7)
        .text_size(11.5).text_color(t.dim).cursor_pointer().hover((s) => s.bg(t.hover).text_color(t.foreground))
        .on_click((_e, cx) => { toggleFold(g.key); this.fit(); cx.notify(); })
        .child(div().w(10).flex_none().child(folded ? "▸" : "▾"))
        .child(div().flex_1().child(g.title))
        .when(folded, (el) => el.child(div().flex_none().child(this.summary(list))));
      if (folded) return [head];
      if (!g.bySpace) return [head, ...list.map((term) => this.compactRow(g.key, term, t))];
      return [head, ...bySpace(list).flatMap((sp) => [
        h_flex().id(`space-${g.key}-${sp.key}`).h(ROW).flex_none().pl(26).pr(8).gap(6).items_center()
          .text_size(11).text_color(t.muted)
          .child(div().flex_1().min_w(0).truncate().child(sp.name || "（未知 space）"))
          .child(div().flex_none().text_color(t.dim).child(String(sp.terms.length))),
        ...sp.terms.map((term) => this.compactRow(g.key, term, t, false).pl(18)),
      ])];
    });
    return v_flex().id("root").size_full().min_h(0).bg(t.chrome).text_size(13).text_color(t.foreground)
      .child(v_flex().flex_1().min_h(0).px(8).overflow_y_scrollbar()
        .when(sections.length === 0, (el) => el.child(div().px(8).text_size(12).text_color(t.dim).child("沒有執行中的角色")))
        .children(sections));
  }

  // A folded group's line: how many need you or are working, else how many there are.
  summary(list) {
    const blocked = list.filter((x) => x.status === "blocked").length;
    const working = list.filter((x) => x.status === "working").length;
    if (blocked) return `${blocked} 個${STATUS.blocked}`;
    if (working) return `${working} 個${STATUS.working}`;
    return String(list.length);
  }

  // The right-click popup for one terminal.
  renderMenu(t, menu) {
    const overlay = props()?.overlay;
    const close = () => { if (overlay != null) closeOverlay(overlay); };
    const term = terminals().find((x) => x.address === menu.address && x.state === "live");
    const item = (id, label, act) => div().id(id).px(10).py(5).rounded(5).cursor_pointer()
      .hover((s) => s.bg(t.hover))
      .on_click((_e, cx) => { act(); close(); cx.notify(); })
      .child(label);
    if (!term) return v_flex().id("root").p(6).text_size(13).text_color(t.dim).child("終端機已結束");
    const shown = hasPane(term.address);
    return v_flex().id("root").p(4).gap(2).text_size(13).text_color(t.foreground)
      .child(div().px(10).py(4).text_size(11.5).text_color(t.dim).child(`${term.labels[menu.key]} · ${spaceOf(term)} · ${term.address}`))
      .child(item("m-go", shown ? "前往" : "開成分頁", () => showTerminal(term.address)))
      .when(shown, (el) => el.child(item("m-park", "收回背景", () => run("terminal.park", { terminal: term.address }))));
  }

  render(cx) {
    const t = theme();
    const p = props() ?? {};
    if (p.menu) return this.renderMenu(t, p.menu);
    if (p.compact) return this.renderCompact(t);
    const overlay = p.overlay;
    const sections = GROUPS.flatMap((g) => {
      const list = roleTerminals(g.key);
      return [
        div().pt(6).text_size(12).font_semibold().text_color(t.muted).child(g.title),
        ...(list.length === 0
          ? [div().px(10).text_color(t.dim).child("沒有執行中的終端機。")]
          : !g.bySpace
            ? list.map((term) => this.row(g.key, term, t))
            : bySpace(list).flatMap((sp) => [
                h_flex().id(`dspace-${sp.key}`).px(10).pt(4).gap(6).text_size(12).text_color(t.muted)
                  .child(div().child(sp.name || "（未知 space）"))
                  .child(div().text_color(t.dim).child(String(sp.terms.length))),
                ...sp.terms.map((term) => this.row(g.key, term, t, false)),
              ])),
      ];
    });
    return v_flex().id("root").track_focus(this.h).on_key_down((e, cx) => this.onKey(e, cx))
      .size_full().bg(t.surface).p(12).gap(4).text_size(13).text_color(t.foreground)
      .child(h_flex().justify_between().items_center()
        .child(div().font_semibold().child("角色終端機"))
        .when(overlay != null, (el) => el.child(button("close", "關閉", t, () => closeOverlay(overlay)))))
      .children(sections)
      .child(div().pt(6).text_size(12).text_color(t.dim).child("按 1–4 跳到 Relay 角色；右鍵看更多動作；Esc 關閉"));
  }
}
