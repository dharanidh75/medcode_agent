import { supabase } from './supabaseClient';
import { sessionRequest } from './sessionRequest.mjs';

const backendUrl = (import.meta.env.VITE_BACKEND_URL || 'http://localhost:8000').replace(/\/+$/, '');

export function apiFetch(path, options) {
  return sessionRequest(supabase.auth, fetch, backendUrl + path, options);
}
