import test, { after, before } from "node:test";
import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { createServer } from "vite";

let server;
let InconclusiveDecision;
before(async () => {
  server = await createServer({
    root: fileURLToPath(new URL("../", import.meta.url)),
    optimizeDeps: { noDiscovery: true, include: [] },
    server: { middlewareMode: true, hmr: false, ws: false },
    appType: "custom",
  });
  ({ InconclusiveDecision } = await server.ssrLoadModule("/src/InconclusiveDecision.tsx"));
});
after(async () => server?.close());

function render({ comment, decision = null, documentsOpened = true, disabled = false,
  canEscalate = false, hardLine = false } = {}) {
  return renderToStaticMarkup(createElement(InconclusiveDecision, {
    clause: {
      assessment: { recommendation: decision, hard_line: hardLine },
      counsel_comment: comment,
      confirmed: false,
      can_escalate_inconclusive: canEscalate,
    },
    documentsOpened, disabled, async save() {},
  }));
}

function button(html, label) {
  const buttons = html.match(/<button\b[^>]*>[\s\S]*?<\/button>/g) ?? [];
  const found = buttons.find(markup => markup.includes(`>${label}</button>`));
  assert.ok(found, `Missing ${label} button`);
  return found;
}

function isDisabled(markup) {
  return /\bdisabled=""/.test(markup);
}

test("inconclusive review offers three decisions and a mandatory comment", () => {
  const html = render();
  for (const label of ["Counter", "Escalate", "Reject"]) button(html, label);
  assert.match(html, /Comment \(mandatory\)/);
  assert.match(html, /<textarea\b[^>]*\brequired=""/);
  assert.doesNotMatch(html, />Accept<|Playbook position|Fallback|Committed annual volume|Supporting passages/);
});

test("recording requires a selected action, a nonblank comment and opened documents", () => {
  const blocked = [
    { decision: "counter" },
    { decision: "counter", comment: "   " },
    { decision: null, comment: "Counsel requires revised wording." },
    { decision: "counter", comment: "Counsel requires revised wording.", documentsOpened: false },
  ];
  for (const values of blocked) {
    assert.ok(isDisabled(button(render(values), "Record decision")));
  }
  const ready = render({ decision: "counter", comment: "Counsel requires revised wording." });
  assert.equal(isDisabled(button(ready, "Record decision")), false);
});

test("the earlier AI action is not preselected as a counsel decision", () => {
  const html = render({ decision: "counter" });
  assert.match(button(html, "Counter"), /aria-pressed="false"/);
  assert.ok(isDisabled(button(html, "Record decision")));
});

test("view-only controls stay disabled even when the review fields are populated", () => {
  const html = render({ decision: "reject", comment: "The proposed term is not acceptable.",
    disabled: true, canEscalate: true });
  for (const label of ["Counter", "Escalate", "Reject", "Record decision"]) {
    assert.ok(isDisabled(button(html, label)));
  }
  assert.match(html, /<textarea\b[^>]*\bdisabled=""/);
});

test("hard lines and unknown routes disable escalation using the backend permission flag", () => {
  for (const hardLine of [false, true]) {
    assert.ok(isDisabled(button(render({ hardLine, canEscalate: false }), "Escalate")));
  }
  assert.equal(isDisabled(button(render({ canEscalate: true }), "Escalate")), false);
});
