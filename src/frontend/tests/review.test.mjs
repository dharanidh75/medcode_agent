import test from 'node:test';
import assert from 'node:assert/strict';
import {highlightParts, draftCodes} from '../src/review.mjs';

test('overlapping highlights preserve literal document text', () => {
  const text = '<b>sample</b> text';
  const parts = highlightParts(text, [{source_span:'sample'}, {source_span:'ample</b>'}]);
  assert.equal(parts.map(p => p.text).join(''), text);
  assert.equal(parts.filter(p => p.marked).map(p => p.text).join(''), 'sample</b>');
});

test('draft distinguishes review state and withholds flagged suggestions', () => {
  const row = {category:'diagnoses',concept:'sample',matched_code:'FLAG'};
  const draft = draftCodes([{...row,status:'flagged'}, {...row,status:'unreviewed',matched_code:'PENDING'},
    {...row,status:'corrected',corrected_code:'EDIT'}]);
  assert.match(draft,/unreviewed: PENDING/);
  assert.match(draft,/corrected: EDIT/);
  assert.doesNotMatch(draft,/FLAG|Final Code/);
});

import { decisions, progress } from '../src/review.mjs';

test('only confirmed decisions are submitted without source text or stale edits', () => {
  const original = {concept:'sample', matched_code:'TEST', status:'flagged', corrected_code:'OLD', source_span:'private'};
  assert.deepEqual(decisions([original]), [{concept:'sample',matched_code:'TEST',status:'flagged',corrected_code:null}]);
  assert.equal(original.corrected_code, 'OLD');
});

test('empty and partial reviews stay open', () => {
  assert.equal(progress([]).complete, false);
  const rows = [{status:'approved'}, {status:'corrected'}];
  assert.equal(progress(rows).complete, true);
  assert.deepEqual(progress([...rows,{status:'flagged'},{}]), {resolved:2,flagged:1,complete:false});
});
