export async function sessionRequest(auth, send, url, options = {}) {
  const { data: { session } } = await auth.getSession();
  if (!session) throw new Error('Sign in required');
  const headers = new Headers(options.headers);
  headers.set('Authorization', 'Bearer ' + session.access_token);
  const response = await send(url, { ...options, headers, cache: 'no-store' });
  if (response.status === 401) {
    const { data } = await auth.getSession();
    if (data.session?.access_token === session.access_token) {
      await auth.signOut({ scope: 'local' });
    }
    throw new Error('Session expired. Please sign in again.');
  }
  return response;
}
