const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

class Element {
  constructor() {
    this.children = [];
    this.textContent = '';
    this.value = '';
    this.classList = { add() {}, remove() {}, toggle() {} };
  }
  append(...items) { this.children.push(...items); }
  replaceChildren(...items) { this.children = items; }
  addEventListener() {}
  setAttribute() {}
  focus() {}
}

(async () => {
  const elements = new Map();
  const get = id => {
    if (!elements.has(id)) elements.set(id, new Element());
    return elements.get(id);
  };
  let read = false;
  let cancelled = false;
  let released = false;
  const reader = {
    async read() {
      if (read) return { done: true };
      read = true;
      const block = 'event: meta\ndata: {"outcome":"handoff","ticket_id":"persisted-ticket"}\n\n';
      return { done: false, value: new TextEncoder().encode(block) };
    },
    async cancel() { cancelled = true; },
    releaseLock() { released = true; }
  };
  const context = vm.createContext({
    document: { getElementById: get, createElement: () => new Element() },
    TextDecoder,
    fetch: async path => path === '/chat/stream'
      ? { ok: true, body: { getReader: () => reader } }
      : { ok: true, json: async () => ({ domain: 'supply_chain' }) }
  });
  vm.runInContext(fs.readFileSync('support_agent/web/app.js', 'utf8'), context);
  await vm.runInContext('sendQuestion("Review my shipment")', context);
  const flatten = element => [element.textContent, ...element.children.flatMap(flatten)];
  const text = flatten(get('messages')).join('\n');
  assert.match(text, /Ticket persisted-ticket/);
  assert.match(text, /Response interrupted/);
  assert.equal(get('sendButton').disabled, false);
  assert.ok(cancelled && released);
  console.log('Interrupted stream preserves ticket and releases reader');
})().catch(error => { console.error(error); process.exitCode = 1; });
