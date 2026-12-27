import test from 'node:test';
import assert from 'node:assert/strict';
import { sessionRequest } from '../src/sessionRequest.mjs';

test('signed out requests never leave the browser', async () => {
  const auth = { getSession: async () => ({ data: { session: null } }) };
  await assert.rejects(sessionRequest(auth, assert.fail, '/requests'), /Sign in/);
});

test('send bearer and version, expire only the same session', async () => {
  for (const renewed of [false, true]) {
    let signedOut = false;
    let token = 'fixture';
    const auth = {
      getSession: async () => ({ data: { session: { access_token: token } } }),
      signOut: async () => { signedOut = true; }
    };
    const send = async (_, options) => {
      assert.equal(options.headers.get('Authorization'), 'Bearer fixture');
      assert.equal(options.headers.get('X-Review-Version'), '2');
      assert.equal(options.cache, 'no-store');
      if (renewed) token = 'renewed';
      return {status: 401};
    };
    await assert.rejects(sessionRequest(auth, send, '/requests', {
      headers: {'X-Review-Version': '2'}
    }), /expired/);
    assert.equal(signedOut, !renewed);
  }
});
