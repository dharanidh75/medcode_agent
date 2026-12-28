import test from 'node:test';
import assert from 'node:assert/strict';
import { createServer } from 'vite';
import { createElement as h } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';

test('report renders all saved decisions with escaped source text and no unrelated input', async () => {
  const server = await createServer({ server: { middlewareMode: true, hmr: false }, appType: 'custom' });
  try {
    const { ReportView } = await server.ssrLoadModule('/src/Reporting.jsx');
    const report = { request_id: 'one', revision: 3, withheld: 1, raw_input: 'unrelated',
      entries: Array.from({ length: 32 }, (_, i) => ({ position: i+1, system: 'Test', code: 'NEW',
        original: 'OLD', decision: 'corrected', pages: [1], evidence: '<sample> ' + i })) };
    const html = renderToStaticMarkup(h(MemoryRouter, null, h(ReportView, { report })));
    assert.equal(html.match(/<article/g).length, 32);
    assert.match(html, /&lt;sample&gt; 31/);
    assert.match(html, /Reviewer correction from OLD/);
    assert.doesNotMatch(html, /unrelated/);
  } finally {
    await server.close();
  }
});
