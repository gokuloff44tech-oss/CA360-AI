import Papa from 'papaparse';

const rawApiBase = ((import.meta.env.VITE_API_BASE_URL as string | undefined) ?? '').trim().replace(/\/+$/, '');
export const API_BASE =
  rawApiBase && !rawApiBase.startsWith('http://') && !rawApiBase.startsWith('https://') && !rawApiBase.startsWith('/')
    ? `https://${rawApiBase}`
    : rawApiBase;

const mode = new URLSearchParams(window.location.search).get('sample');
if (mode === '1') sessionStorage.setItem('ca360-sample', '1');
if (mode === '0') sessionStorage.removeItem('ca360-sample');
export const DEMO_MODE = sessionStorage.getItem('ca360-sample') === '1' || (import.meta.env.VITE_DEMO_MODE as string | undefined) === 'true';

export const isDemoMode = () => DEMO_MODE;

export async function apiCall<T>(path: string, init?: RequestInit): Promise<T | null> {
  if (isDemoMode()) return null;
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { 'Content-Type': 'application/json', ...(init?.headers ?? {}) },
    ...init,
  });
  if (!res.ok) {
    let detail = `API error ${res.status}`;
    try {
      const body = await res.json();
      if (body?.detail) detail = String(body.detail);
    } catch {
      // keep HTTP status message
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export async function apiUpload<T>(path: string, formData: FormData): Promise<T | null> {
  if (isDemoMode()) return null;
  const res = await fetch(`${API_BASE}${path}`, {
    method: 'POST',
    body: formData,
  });
  if (!res.ok) {
    let detail = `Upload error ${res.status}`;
    try {
      const body = await res.json();
      if (body?.detail) detail = String(body.detail);
    } catch {
      // keep HTTP status message
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export async function apiDownloadBlob(path: string, init?: RequestInit): Promise<Blob | null> {
  if (isDemoMode()) return null;
  const res = await fetch(`${API_BASE}${path}`, init);
  if (!res.ok) throw new Error(`Download error ${res.status}`);
  return res.blob();
}

export function parseCsvText(text: string): Record<string, string>[] {
  const result = Papa.parse<Record<string, string>>(text.trim(), {
    header: true,
    skipEmptyLines: 'greedy',
    transformHeader: h => h.trim(),
  });
  if (result.errors.length && !result.data.length) {
    throw new Error(result.errors[0]?.message || 'Unable to parse CSV');
  }
  return result.data;
}

export function exportRows(rows: (string | number)[][]) {
  return Papa.unparse(rows, { escapeFormulae: true });
}

export function downloadCsv(filename: string, content: string) {
  const blob = new Blob([content], { type: 'text/csv;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

/** SHA-256 hex hash of file contents for duplicate detection. */
export async function hashFile(file: File): Promise<string> {
  if (!window.crypto?.subtle) return `${file.name}-${file.size}`;
  const buf = await file.arrayBuffer();
  const digest = await window.crypto.subtle.digest('SHA-256', buf);
  return Array.from(new Uint8Array(digest)).map(b => b.toString(16).padStart(2, '0')).join('');
}

export const ACCEPTED_TYPES = ['.pdf', '.csv', '.xlsx', '.xls', '.jpg', '.jpeg', '.png'];
export const MAX_FILE_SIZE = 10 * 1024 * 1024;

export function validateFile(file: File): string | null {
  const ext = '.' + file.name.split('.').pop()?.toLowerCase();
  if (!ACCEPTED_TYPES.includes(ext)) return `Unsupported file type ${ext}. Allowed: ${ACCEPTED_TYPES.join(', ')}`;
  if (file.size > MAX_FILE_SIZE) return 'File exceeds the 10 MB limit.';
  return null;
}

export const todayISO = () => new Date().toISOString().slice(0, 10);
export const nowISO = () => new Date().toISOString();

export function printPage() {
  window.print();
}
