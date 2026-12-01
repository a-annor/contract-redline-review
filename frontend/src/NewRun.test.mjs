import test, { after, before } from "node:test";
import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { createServer } from "vite";

let server;
let NewRunDialog;
let UploadDocumentsPage;
before(async () => {
  server = await createServer({
    root: fileURLToPath(new URL("../", import.meta.url)),
    optimizeDeps: { noDiscovery: true, include: [] },
    server: { middlewareMode: true, hmr: false, ws: false },
    appType: "custom",
  });
  ({ NewRunDialog, UploadDocumentsPage } = await server.ssrLoadModule("/src/NewRun.tsx"));
});
after(async () => server?.close());

const matter = { matter_id: "example", merchant: { legal_name: "Example Merchant" }, deal: {}, documents: [] };

test("new run offers one upload path and preserves an editable title", () => {
  const html = renderToStaticMarkup(createElement(NewRunDialog, {
    matters: [matter], draft: { matter, title: "Example Merchant", titleEdited: false },
    close() {}, next() {},
  }));
  assert.match(html, /value="Example Merchant"/);
  assert.match(html, />Continue</);
  assert.match(html, />Cancel</);
  assert.doesNotMatch(html, /Use demo documents|: review/);
});

test("upload page requires markup and keeps supporting documents optional", () => {
  const html = renderToStaticMarkup(createElement(UploadDocumentsPage, {
    matter, markup: null, files: [], busy: false, setMarkup() {}, setFiles() {}, back() {}, async start() {},
  }));
  assert.match(html, /Upload documents/);
  assert.match(html, /Required\. One DOCX with tracked changes/);
  assert.match(html, /Optional\. PDF, DOCX, PNG or JPEG/);
  assert.match(html, /disabled=""[^>]*>.*?Start review/s);
  assert.doesNotMatch(html, /Demo documents|Redlines from deal registry/);
});
