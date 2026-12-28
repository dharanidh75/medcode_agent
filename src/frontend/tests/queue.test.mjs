import test from 'node:test';
import assert from 'node:assert/strict';
import {mergeQueue} from '../src/queue.mjs';

test('refresh retains local upload and replaces completed request exactly once', () => {
  const pending = {localId:'local', requestId:null, status:'uploading'};
  const row = {request_id:'one',status:'done',count:2};
  const result = mergeQueue([pending,{requestId:'one',localId:'stable',file:{}}],[row,row],new Set());
  assert.equal(result.length,2);
  assert.equal(result[0],pending);
  assert.equal(result[1].localId,'stable');
  assert.equal(result[1].count,2);
  assert.equal(result[1].file,undefined);
});

test('polling skips dismissed requests and surfaces stalled jobs', () => {
  const result=mergeQueue([], [{request_id:'hidden'}, {request_id:'two',stalled:true}],new Set(['hidden']));
  assert.equal(result.length,1);
  assert.equal(result[0].stalled,true);
});
