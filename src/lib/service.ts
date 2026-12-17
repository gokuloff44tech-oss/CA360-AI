import Papa from 'papaparse';

export const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? '';
export const DEMO_MODE = (import.meta.env.VITE_DEMO_MODE as string | undefined) !== 'false';

export const isDemoMode = () => DEMO_MODE || !API_BASE;

export async function apiCall<T>(path: string, init?: RequestInit): Promise<T | null> {
  if (isDemoMode()) return null;
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...init,
  });
  if (!res.ok) throw new Error(`API error ${res.status}`);
  return res.json() as Promise<T>;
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
