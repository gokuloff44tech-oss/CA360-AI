import {
  ArrowUp, Bot, Copy, Mic, Paperclip, Plus, Square, Volume2, VolumeX, Trash2, Info,
} from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { PageHeader } from '@/components/AppLayout';
import { Badge } from '@/components/ui';
import { draftKey, useStore } from '@/store/useStore';
import { answerQuestion } from '@/lib/recon';
import { engagementChecklist } from '@/data/seed';
import { toBackendPeriod } from '@/lib/backendSync';
import { apiCall, apiDownloadBlob } from '@/lib/service';
import type { ChatMessage, Conversation } from '@/types';

const MODES: Conversation['mode'][] = ['Client Records', 'Regulatory Research', 'Document Analysis', 'General CA Assistance'];

const SUGGESTIONS = [
  'Which invoices require my attention?',
  'Explain the ₹500 discrepancy.',
  'Which documents are missing?',
  'Prepare a client follow-up message.',
  "Summarise this client's GST reconciliation.",
  'What evidence should I review?',
  'Show my pending tasks.',
];

/* Minimal typings for browser speech APIs */
interface SpeechRecognitionLike {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  onresult: ((e: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
  onerror: ((e: { error: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

export default function Assistant() {
  const s = useStore();
  const nav = useNavigate();
  const [activeId, setActiveId] = useState(s.conversations[0]?.id ?? '');
  const [input, setInput] = useState('');
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const [listening, setListening] = useState(false);
  const [micError, setMicError] = useState('');
  const [speaking, setSpeaking] = useState(false);
  const [voice, setVoice] = useState('en-IN');
  const [mode, setMode] = useState<Conversation['mode']>('Client Records');
  const scrollRef = useRef<HTMLDivElement>(null);
  const recogRef = useRef<SpeechRecognitionLike | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);

  const client = s.clients.find(c => c.id === s.selectedClientId) ?? null;
  const conv = s.conversations.find(c => c.id === activeId);
  const recon = s.reconResults[draftKey(s.selectedClientId, s.financialYear)] ?? null;

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight });
  }, [conv?.messages.length, busy]);

  const speechSupported = useMemo(() =>
    typeof window !== 'undefined' && ('SpeechRecognition' in window || 'webkitSpeechRecognition' in window), []);

  const send = async (text: string) => {
    const q = text.trim();
    if (!q || busy || !conv) return;
    const userMsg: ChatMessage = { id: `m${Date.now()}`, role: 'user', text: q, at: new Date().toISOString() };
    s.updateConversation(conv.id, {
      messages: [...conv.messages, userMsg],
      title: conv.messages.length === 0 ? q.slice(0, 48) : conv.title,
      mode,
      clientId: s.selectedClientId,
      period: s.financialYear,
    });
    setInput('');
    setBusy(true);

    if (s.backendOnline) {
      try {
        if (mode === 'Regulatory Research') {
          const qa = await apiCall<{
            answer?: string;
            abstained?: boolean;
            citations?: Array<{ provision?: string; document_type?: string }>;
          }>('/api/qa', {
            method: 'POST',
            body: JSON.stringify({
              question: q,
              tax_year: `TY ${s.financialYear}`,
              client_id: s.selectedClientId,
            }),
          });
          if (qa?.answer) {
            const citLabel = qa.citations?.[0]?.document_type || 'Regulatory Corpus';
            const reply: ChatMessage = {
              id: `m${Date.now()}r`,
              role: 'assistant',
              text: qa.answer,
              at: new Date().toISOString(),
              source: `Backend Q&A • ${citLabel}`,
            };
            const c2 = useStore.getState().conversations.find(c => c.id === conv.id);
            s.updateConversation(conv.id, { messages: [...(c2?.messages ?? []), reply] });
            setBusy(false);
            return;
          }
        } else {
          const chat = await apiCall<{
            answer?: string;
            evidence_ids?: string[];
            mode?: string;
          }>('/api/assistant/chat', {
            method: 'POST',
            body: JSON.stringify({
              client_id: s.selectedClientId,
              period: toBackendPeriod('November', s.financialYear),
              question: q,
            }),
          });
          if (chat?.answer) {
            const reply: ChatMessage = {
              id: `m${Date.now()}r`,
              role: 'assistant',
              text: chat.answer,
              at: new Date().toISOString(),
              evidence: (chat.evidence_ids ?? []).map(eid => ({ label: `Finding ${eid}`, kind: 'gst' as const, refId: eid })),
              source:
                chat.mode === 'live_ai'
                  ? 'Live AI Microservice (FastAPI Gateway)'
                  : chat.mode === 'live_gemini'
                    ? 'Google AI Studio (Gemini 2.5 Flash • Grounded)'
                    : 'Backend Evidence Fallback (FastAPI)',
            };
            const c2 = useStore.getState().conversations.find(c => c.id === conv.id);
            s.updateConversation(conv.id, { messages: [...(c2?.messages ?? []), reply] });
            setBusy(false);
            return;
          }
        }
      } catch {
        // fallback cleanly to local deterministic helper
      }
    }

    setTimeout(() => {
      const { text: answer, evidence, source } = answerQuestion(q, {
        client,
        recon,
        docs: s.documents.filter(d => d.clientId === s.selectedClientId).map(d => ({ category: d.category, status: d.status, fileName: d.fileName })),
        missingDocs: getMissing(s, client?.id ?? ''),
        tasks: s.tasks,
        audit: s.auditFindings,
      });
      const reply: ChatMessage = {
        id: `m${Date.now()}r`, role: 'assistant', text: answer, at: new Date().toISOString(),
        evidence, source,
      };
      const c2 = useStore.getState().conversations.find(c => c.id === conv.id);
      s.updateConversation(conv.id, { messages: [...(c2?.messages ?? []), reply] });
      setBusy(false);
    }, 350);
  };

  const toggleMic = () => {
    if (listening) { recogRef.current?.stop(); setListening(false); return; }
    if (!speechSupported) { setMicError('Speech recognition is not supported in this browser. Please type your question instead.'); return; }
    setMicError('');
    const Ctor = (window as unknown as { SpeechRecognition?: new () => SpeechRecognitionLike; webkitSpeechRecognition?: new () => SpeechRecognitionLike });
    const Rec = Ctor.SpeechRecognition ?? Ctor.webkitSpeechRecognition;
    if (!Rec) { setMicError('Speech recognition is unavailable. Please type your question instead.'); return; }
    const recog = new Rec();
    recogRef.current = recog;
    recog.lang = voice;
    recog.continuous = false;
    recog.interimResults = false;
    recog.onresult = e => {
      const transcript = e.results[0]?.[0]?.transcript ?? '';
      setInput(t => (t ? t + ' ' : '') + transcript);
    };
    recog.onerror = e => {
      setMicError(e.error === 'not-allowed'
        ? 'Microphone access was denied. Allow microphone permission in your browser and try again.'
        : `Voice input error: ${e.error}. Please type your question instead.`);
      setListening(false);
    };
    recog.onend = () => setListening(false);
    try { recog.start(); setListening(true); } catch { setMicError('Could not start the microphone. Please type your question instead.'); }
  };

  const speak = async (text: string) => {
    if (speaking) {
      if (audioRef.current) {
        audioRef.current.pause();
        audioRef.current = null;
      }
      if ('speechSynthesis' in window) window.speechSynthesis.cancel();
      setSpeaking(false);
      return;
    }
    if (s.backendOnline) {
      try {
        setSpeaking(true);
        const blob = await apiDownloadBlob('/api/assistant/tts', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ text }),
        });
        if (blob) {
          const url = URL.createObjectURL(blob);
          const audio = new Audio(url);
          audioRef.current = audio;
          audio.onended = () => {
            URL.revokeObjectURL(url);
            audioRef.current = null;
            setSpeaking(false);
          };
          audio.onerror = () => {
            URL.revokeObjectURL(url);
            audioRef.current = null;
            setSpeaking(false);
          };
          await audio.play();
          return;
        }
      } catch {
        setSpeaking(false);
      }
    }
    if (!('speechSynthesis' in window)) return;
    const u = new SpeechSynthesisUtterance(text);
    u.lang = voice;
    u.onend = () => setSpeaking(false);
    setSpeaking(true);
    window.speechSynthesis.speak(u);
  };

  const lastAssistant = conv?.messages[conv.messages.length - 1]?.role === 'assistant' ? conv.messages[conv.messages.length - 1] : undefined;

  return (
    <div className="animate-fade-in flex flex-col lg:flex-row gap-4 min-h-[calc(100vh-9rem)]">
      <aside className="lg:w-60 shrink-0 space-y-2">
        <button className="btn-primary w-full" onClick={() => { const id = s.addConversation(); setActiveId(id); }}>
          <Plus size={15} /> New conversation
        </button>
        <div className="card p-2 max-h-56 lg:max-h-72 overflow-y-auto">
          {s.conversations.map(c => (
            <button
              key={c.id}
              onClick={() => setActiveId(c.id)}
              className={`w-full text-left rounded-lg px-3 py-2 text-[12.5px] group flex items-center gap-2 ${c.id === activeId ? 'bg-primary-50 dark:bg-navy-700 text-primary-700 dark:text-white font-semibold' : 'text-ink-600 dark:text-ink-300 hover:bg-ink-100 dark:hover:bg-navy-700'}`}
            >
              <span className="truncate flex-1">{c.title}</span>
              {s.conversations.length > 1 && (
                <span
                  role="button"
                  tabIndex={0}
                  className="opacity-0 group-hover:opacity-100 text-ink-400 hover:text-red-500"
                  onClick={e => { e.stopPropagation(); s.deleteConversation(c.id); if (activeId === c.id) setActiveId(s.conversations.find(x => x.id !== c.id)?.id ?? ''); }}
                >
                  <Trash2 size={13} />
                </span>
              )}
            </button>
          ))}
        </div>
        <div className="card p-3 space-y-2.5">
          <div>
            <label className="label">Mode</label>
            <select className="input" value={mode} onChange={e => setMode(e.target.value as Conversation['mode'])}>
              {MODES.map(m => <option key={m}>{m}</option>)}
            </select>
          </div>
          <div>
            <label className="label">Client context</label>
            <select className="input" value={s.selectedClientId} onChange={e => s.setClient(e.target.value)}>
              {s.clients.filter(c => c.status !== 'Archived').map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select>
          </div>
          <div>
            <label className="label">Financial period</label>
            <select className="input" value={s.financialYear} onChange={e => s.setYear(e.target.value)}>
              <option value="2026-27">FY 2026–27</option>
              <option value="2025-26">FY 2025–26</option>
            </select>
          </div>
        </div>
        <p className="text-[11px] text-ink-400 px-1 flex items-start gap-1.5">
          <Info size={12} className="shrink-0 mt-0.5" />
          Responses are rule-based demo answers generated from local workspace data — not a live AI model.
        </p>
      </aside>

      <section className="card flex-1 flex flex-col min-h-[60vh] overflow-hidden">
        <div ref={scrollRef} className="flex-1 overflow-y-auto p-4 lg:p-6 space-y-4">
          {(!conv || conv.messages.length === 0) && (
            <div className="text-center py-8">
              <div className="h-12 w-12 rounded-full bg-primary-50 dark:bg-navy-700 text-primary-600 flex items-center justify-center mx-auto">
                <Bot size={22} />
              </div>
              <h3 className="mt-3 text-[15px] font-semibold text-ink-900 dark:text-white">Ask CA360</h3>
              <p className="text-[12.5px] text-ink-500 mt-1 max-w-md mx-auto">
                Answers are grounded in the selected client's actual workspace data — reconciliation results, documents, tasks and findings. If the data isn't there, CA360 says so.
              </p>
              <div className="mt-4 flex flex-wrap justify-center gap-2 max-w-xl mx-auto">
                {SUGGESTIONS.map(q => (
                  <button key={q} onClick={() => send(q)} className="rounded-full border border-ink-200 dark:border-navy-600 px-3 py-1.5 text-[12px] font-medium text-ink-600 dark:text-ink-300 hover:border-primary-500 hover:text-primary-600 transition">
                    {q}
                  </button>
                ))}
              </div>
            </div>
          )}

          {conv?.messages.map(m => (
            <div key={m.id} className={`flex ${m.role === 'user' ? 'justify-end' : 'justify-start'}`}>
              <div className={`max-w-[85%] lg:max-w-[75%] rounded-2xl px-4 py-3 ${m.role === 'user' ? 'bg-navy-900 text-white' : 'bg-ink-100 dark:bg-navy-700 text-ink-900 dark:text-white'}`}>
                <p className="text-[13px] whitespace-pre-line leading-relaxed">{m.text}</p>
                {m.evidence && m.evidence.length > 0 && (
                  <div className="mt-2.5 pt-2.5 border-t border-black/10 dark:border-white/10">
                    <div className="text-[10.5px] font-semibold uppercase text-ink-500 dark:text-ink-300">Evidence</div>
                    <div className="mt-1 flex flex-wrap gap-1.5">
                      {m.evidence.map((ev, i) => (
                        <button
                          key={i}
                          onClick={() => nav(ev.kind === 'gst' ? '/app/gst' : ev.kind === 'audit' ? '/app/audit' : ev.kind === 'doc' ? '/app/documents' : '/app/tasks')}
                          className="rounded-full bg-white dark:bg-navy-800 border border-ink-200 dark:border-navy-600 px-2.5 py-1 text-[11px] font-medium text-primary-600 hover:border-primary-500 transition"
                        >
                          {ev.label} ↗
                        </button>
                      ))}
                    </div>
                  </div>
                )}
                {m.role === 'assistant' && (
                  <div className="mt-2 flex items-center gap-2">
                    <Badge tone="gray">Rule-based demo response</Badge>
                    {m.source && <span className="text-[10.5px] text-ink-400">Source: {m.source}</span>}
                  </div>
                )}
              </div>
            </div>
          ))}

          {busy && (
            <div className="flex justify-start">
              <div className="rounded-2xl bg-ink-100 dark:bg-navy-700 px-4 py-3 flex gap-1.5">
                {[0, 1, 2].map(i => <span key={i} className="h-2 w-2 rounded-full bg-ink-400 animate-bounce" style={{ animationDelay: `${i * 120}ms` }} />)}
              </div>
            </div>
          )}
        </div>

        {lastAssistant && (
          <div className="px-4 lg:px-6 pb-2 flex items-center gap-2 text-[12px]">
            <button className="btn-ghost !h-7 !text-[11px]" onClick={() => { navigator.clipboard?.writeText(lastAssistant.text); setCopied(true); setTimeout(() => setCopied(false), 1500); }}>
              <Copy size={12} /> {copied ? 'Copied' : 'Copy response'}
            </button>
            <button className="btn-ghost !h-7 !text-[11px]" onClick={() => speak(lastAssistant.text)}>
              {speaking ? <VolumeX size={12} /> : <Volume2 size={12} />} {speaking ? 'Stop audio' : 'Read aloud'}
            </button>
          </div>
        )}

        <div className="border-t border-ink-200 dark:border-navy-600 p-3 lg:p-4">
          {micError && <p className="mb-2 text-[12px] text-amber-700 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2">{micError}</p>}
          {listening && <p className="mb-2 text-[12px] text-primary-600 flex items-center gap-1.5"><span className="h-2 w-2 rounded-full bg-red-500 animate-pulse" /> Listening… speak now. Voice uses your browser's speech services; an editable transcript appears below.</p>}
          <div className="flex items-end gap-2">
            <button className="btn-ghost !px-2" title="Attach file (demo)" onClick={() => alert('File attachments connect to the document pipeline when the backend integration is enabled. In demo mode, use the Document Hub upload.')}>
              <Paperclip size={17} />
            </button>
            <div className="relative flex-1">
              <textarea
                value={input}
                onChange={e => setInput(e.target.value)}
                onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(input); } }}
                placeholder={`Ask about ${client?.name ?? 'your client'} — e.g. "Which invoices require my attention?"`}
                className="input !h-11 !pr-24 resize-none"
                rows={1}
              />
              <div className="absolute right-1.5 bottom-1.5 flex items-center gap-1">
                <select value={voice} onChange={e => setVoice(e.target.value)} className="hidden sm:block h-8 rounded-lg border border-ink-200 dark:border-navy-600 bg-white dark:bg-navy-800 text-[11px] px-1.5 text-ink-500" title="Voice language">
                  <option value="en-IN">English (India)</option>
                  <option value="ta-IN">Tamil (India)</option>
                </select>
                <button className="btn-ghost !px-2 !h-8" onClick={toggleMic} title="Voice input">
                  <Mic size={16} className={listening ? 'text-red-500' : ''} />
                </button>
              </div>
            </div>
            {busy
              ? <button className="btn-secondary !h-11 !px-3" onClick={() => setBusy(false)}><Square size={15} /></button>
              : <button className="btn-primary !h-11 !px-3.5" disabled={!input.trim()} onClick={() => send(input)}><ArrowUp size={17} /></button>}
          </div>
        </div>
      </section>
    </div>
  );
}

function getMissing(s: ReturnType<typeof useStore.getState>, clientId: string): string[] {
  const docs = s.documents.filter(d => d.clientId === clientId && d.period === s.financialYear);
  const have = new Set(docs.map(d => d.category));
  return engagementChecklist.filter(c => !have.has(c));
}
