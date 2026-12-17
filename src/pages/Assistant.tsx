import {
  ArrowUp, Bot, Check, Copy, ExternalLink, Headphones, Mic, Plus,
  Sparkles, Square, Trash2, User, Volume2, VolumeX,
} from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Badge } from '@/components/ui';
import { draftKey, useStore } from '@/store/useStore';
import { answerQuestion } from '@/lib/recon';
import { engagementChecklist } from '@/data/seed';
import { toBackendPeriod } from '@/lib/backendSync';
import { apiCall, apiDownloadBlob } from '@/lib/service';
import type { ChatMessage, Conversation } from '@/types';

const MODES: Conversation['mode'][] = ['Client Records', 'Regulatory Research', 'Document Analysis', 'General CA Assistance'];

const STARTER_CARDS = [
  {
    title: 'Explain this HackNorth Project',
    subtitle: 'Architecture, GST engine & safety guardrails',
    prompt: 'What is CA360 AI and how does it help CA firms?',
  },
  {
    title: 'Investigate GST Discrepancy',
    subtitle: 'Inspect INR 500 mismatch & missing INV-003',
    prompt: 'Explain the INR 500 discrepancy and which invoices require attention.',
  },
  {
    title: 'Check Readiness & Pending Work',
    subtitle: 'Missing documents, open tasks & CA approvals',
    prompt: 'Which documents are missing and what tasks are pending?',
  },
  {
    title: 'Research Indian GST Rules',
    subtitle: 'IMS impact on GSTR-3B ITC with official citations',
    prompt: 'How does IMS affect GSTR-3B ITC claims?',
  },
];

/* Minimal typings for browser Web Speech API */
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

function stripMarkdownForSpeech(text: string): string {
  return text
    .replace(/\*\*(.*?)\*\*/g, '$1')
    .replace(/_(.*?)_/g, '$1')
    .replace(/`([^`]+)`/g, '$1')
    .replace(/^[-•#>\s]+/gm, '')
    .replace(/\s+/g, ' ')
    .trim();
}

function renderInlineFormatting(line: string) {
  const tokens = line.split(/(\*\*.*?\*\*|`[^`]+`)/g);
  return tokens.map((tok, idx) => {
    if (tok.startsWith('**') && tok.endsWith('**')) {
      return <strong key={idx} className="font-semibold text-ink-900 dark:text-white">{tok.slice(2, -2)}</strong>;
    }
    if (tok.startsWith('`') && tok.endsWith('`')) {
      return <code key={idx} className="px-1.5 py-0.5 rounded bg-ink-200/70 dark:bg-navy-800 text-[12px] font-mono">{tok.slice(1, -1)}</code>;
    }
    return <span key={idx}>{tok}</span>;
  });
}

function FormattedMessage({ text }: { text: string }) {
  const lines = text.split('\n');
  return (
    <div className="space-y-1.5 text-[13.5px] leading-relaxed">
      {lines.map((line, i) => {
        const trimmed = line.trim();
        if (!trimmed) return <div key={i} className="h-1" />;
        if (trimmed.startsWith('- ') || trimmed.startsWith('• ')) {
          return (
            <div key={i} className="flex items-start gap-2 pl-1">
              <span className="mt-2 h-1.5 w-1.5 rounded-full bg-primary-500 shrink-0" />
              <span>{renderInlineFormatting(trimmed.slice(2))}</span>
            </div>
          );
        }
        if (trimmed.startsWith('_') && trimmed.endsWith('_') && trimmed.length > 2) {
          return <p key={i} className="text-[12px] italic text-ink-500 dark:text-ink-300">{trimmed.slice(1, -1)}</p>;
        }
        return <p key={i}>{renderInlineFormatting(line)}</p>;
      })}
    </div>
  );
}

export default function Assistant() {
  const s = useStore();
  const nav = useNavigate();
  const [activeId, setActiveId] = useState(s.conversations[0]?.id ?? '');
  const [input, setInput] = useState('');
  const [busy, setBusy] = useState(false);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [listening, setListening] = useState(false);
  const [micError, setMicError] = useState('');
  const [speakingMsgId, setSpeakingMsgId] = useState<string | null>(null);
  const [ttsEngine, setTtsEngine] = useState<'elevenlabs' | 'browser' | null>(null);
  const [voice, setVoice] = useState('en-IN');
  const [mode, setMode] = useState<Conversation['mode']>('Client Records');
  const scrollRef = useRef<HTMLDivElement>(null);
  const recogRef = useRef<SpeechRecognitionLike | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);

  const client = s.clients.find(c => c.id === s.selectedClientId) ?? null;
  const conv = s.conversations.find(c => c.id === activeId) ?? s.conversations[0];
  const recon = s.reconResults[draftKey(s.selectedClientId, s.financialYear)] ?? null;

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' });
  }, [conv?.messages.length, busy]);

  useEffect(() => {
    return () => {
      if (audioRef.current) {
        audioRef.current.pause();
        audioRef.current = null;
      }
      if ('speechSynthesis' in window) window.speechSynthesis.cancel();
    };
  }, []);

  const speechSupported = useMemo(
    () => typeof window !== 'undefined' && ('SpeechRecognition' in window || 'webkitSpeechRecognition' in window),
    [],
  );

  const stopSpeaking = () => {
    if (audioRef.current) {
      audioRef.current.pause();
      audioRef.current = null;
    }
    if ('speechSynthesis' in window) window.speechSynthesis.cancel();
    setSpeakingMsgId(null);
    setTtsEngine(null);
  };

  const speak = async (msgId: string, rawText: string) => {
    if (speakingMsgId === msgId) {
      stopSpeaking();
      return;
    }
    stopSpeaking();
    const spokenText = stripMarkdownForSpeech(rawText);
    if (!spokenText) return;

    if (s.backendOnline) {
      try {
        setSpeakingMsgId(msgId);
        setTtsEngine('elevenlabs');
        const blob = await apiDownloadBlob('/api/assistant/tts', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ text: spokenText }),
        });
        if (blob && blob.size > 0) {
          const url = URL.createObjectURL(blob);
          const audio = new Audio(url);
          audioRef.current = audio;
          audio.onended = () => {
            URL.revokeObjectURL(url);
            audioRef.current = null;
            setSpeakingMsgId(null);
            setTtsEngine(null);
          };
          audio.onerror = () => {
            URL.revokeObjectURL(url);
            audioRef.current = null;
            setSpeakingMsgId(null);
            setTtsEngine(null);
          };
          await audio.play();
          return;
        }
      } catch {
        setSpeakingMsgId(null);
        setTtsEngine(null);
      }
    }

    if ('speechSynthesis' in window) {
      const u = new SpeechSynthesisUtterance(spokenText);
      u.lang = voice;
      u.onend = () => {
        setSpeakingMsgId(null);
        setTtsEngine(null);
      };
      setSpeakingMsgId(msgId);
      setTtsEngine('browser');
      window.speechSynthesis.speak(u);
    }
  };

  const appendAssistantReply = async (convId: string, reply: ChatMessage) => {
    const latestConv = useStore.getState().conversations.find(c => c.id === convId);
    s.updateConversation(convId, { messages: [...(latestConv?.messages ?? []), reply] });
    setBusy(false);
    if (useStore.getState().voiceAutoPlay) {
      await speak(reply.id, reply.text);
    }
  };

  const send = async (text: string) => {
    const q = text.trim();
    if (!q || busy || !conv) return;
    stopSpeaking();
    const userMsg: ChatMessage = { id: `m${Date.now()}`, role: 'user', text: q, at: new Date().toISOString() };
    const updatedHistory = [...conv.messages, userMsg];
    s.updateConversation(conv.id, {
      messages: updatedHistory,
      title: conv.messages.length === 0 ? q.slice(0, 44) : conv.title,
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
            citations?: Array<{ source: string; document_type?: string; provision?: string; url?: string }>;
          }>('/api/qa', {
            method: 'POST',
            body: JSON.stringify({
              question: q,
              tax_year: `TY ${s.financialYear}`,
              client_id: s.selectedClientId,
            }),
          });
          if (qa?.answer) {
            await appendAssistantReply(conv.id, {
              id: `m${Date.now()}r`,
              role: 'assistant',
              text: qa.answer,
              at: new Date().toISOString(),
              citations: qa.citations,
              source: `Regulatory RAG • ${qa.citations?.[0]?.document_type || 'Verified Sources'}`,
            });
            return;
          }
        } else {
          const chat = await apiCall<{
            answer?: string;
            evidence_ids?: string[];
            citations?: Array<{ source: string; document_type?: string; provision?: string; url?: string }>;
            mode?: string;
          }>('/api/assistant/chat', {
            method: 'POST',
            body: JSON.stringify({
              client_id: s.selectedClientId,
              period: toBackendPeriod('November', s.financialYear),
              question: q,
              history: updatedHistory.slice(-6).map(m => ({ role: m.role, text: m.text })),
            }),
          });
          if (chat?.answer) {
            await appendAssistantReply(conv.id, {
              id: `m${Date.now()}r`,
              role: 'assistant',
              text: chat.answer,
              at: new Date().toISOString(),
              evidence: (chat.evidence_ids ?? []).map(eid => ({ label: `Finding ${eid}`, kind: 'gst' as const, refId: eid })),
              citations: chat.citations,
              source:
                chat.mode === 'live_ai'
                  ? 'Live AI Microservice (FastAPI Gateway)'
                  : chat.mode === 'live_gemini'
                    ? 'Google AI Studio (Gemini 2.5 Flash • Grounded)'
                    : 'CA360 Project & Workspace Knowledge RAG',
            });
            return;
          }
        }
      } catch {
        // gracefully fall back to in-browser workspace analyzer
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
      void appendAssistantReply(conv.id, {
        id: `m${Date.now()}r`,
        role: 'assistant',
        text: answer,
        at: new Date().toISOString(),
        evidence,
        source,
      });
    }, 300);
  };

  const toggleMic = () => {
    if (listening) {
      recogRef.current?.stop();
      setListening(false);
      return;
    }
    if (!speechSupported) {
      setMicError('Speech recognition is unavailable in this browser. Type your question below instead.');
      return;
    }
    setMicError('');
    const Ctor = window as unknown as {
      SpeechRecognition?: new () => SpeechRecognitionLike;
      webkitSpeechRecognition?: new () => SpeechRecognitionLike;
    };
    const Rec = Ctor.SpeechRecognition ?? Ctor.webkitSpeechRecognition;
    if (!Rec) {
      setMicError('Speech recognition is unavailable. Please type your question instead.');
      return;
    }
    const recog = new Rec();
    recogRef.current = recog;
    recog.lang = voice;
    recog.continuous = false;
    recog.interimResults = false;
    recog.onresult = e => {
      const transcript = (e.results[0]?.[0]?.transcript ?? '').trim();
      if (!transcript) return;
      if (s.voiceAutoPlay) {
        void send(transcript);
      } else {
        setInput(t => (t ? `${t} ${transcript}` : transcript));
      }
    };
    recog.onerror = e => {
      setMicError(
        e.error === 'not-allowed'
          ? 'Microphone permission denied. Allow microphone access in browser settings and retry.'
          : `Voice input error: ${e.error}. Type your question below instead.`,
      );
      setListening(false);
    };
    recog.onend = () => setListening(false);
    try {
      recog.start();
      setListening(true);
    } catch {
      setMicError('Could not start the microphone. Type your question below instead.');
    }
  };

  return (
    <div className="animate-fade-in flex flex-col lg:flex-row gap-4 h-[calc(100vh-8.2rem)]">
      {/* Left ChatGPT-style thread & workspace rail */}
      <aside className="lg:w-68 shrink-0 flex flex-col gap-2.5 overflow-y-auto">
        <button
          className="btn-primary w-full !justify-start"
          onClick={() => {
            const id = s.addConversation();
            setActiveId(id);
          }}
        >
          <Plus size={16} /> New Chat
        </button>

        <div className="card p-2 space-y-1 max-h-56 lg:max-h-64 overflow-y-auto">
          <div className="px-2 py-1 text-[10.5px] font-semibold uppercase tracking-wide text-ink-400">Recent Chats</div>
          {s.conversations.map(c => (
            <button
              key={c.id}
              onClick={() => setActiveId(c.id)}
              className={`w-full text-left rounded-lg px-2.5 py-2 text-[12.5px] group flex items-center gap-2 transition ${
                c.id === conv?.id
                  ? 'bg-primary-50 dark:bg-navy-700 text-primary-700 dark:text-white font-semibold'
                  : 'text-ink-600 dark:text-ink-300 hover:bg-ink-100 dark:hover:bg-navy-700'
              }`}
            >
              <Bot size={13} className="shrink-0 opacity-70" />
              <span className="truncate flex-1">{c.title}</span>
              {s.conversations.length > 1 && (
                <span
                  role="button"
                  tabIndex={0}
                  className="opacity-0 group-hover:opacity-100 text-ink-400 hover:text-red-500"
                  onClick={e => {
                    e.stopPropagation();
                    s.deleteConversation(c.id);
                    if (activeId === c.id) {
                      setActiveId(s.conversations.find(x => x.id !== c.id)?.id ?? '');
                    }
                  }}
                >
                  <Trash2 size={13} />
                </span>
              )}
            </button>
          ))}
        </div>

        <div className="card p-3 space-y-2.5">
          <div className="text-[10.5px] font-semibold uppercase tracking-wide text-ink-400">Grounding Context</div>
          <div>
            <label className="label">Active Client</label>
            <select className="input !h-9 !text-[12.5px]" value={s.selectedClientId} onChange={e => s.setClient(e.target.value)}>
              {s.clients.filter(c => c.status !== 'Archived').map(c => (
                <option key={c.id} value={c.id}>{c.name}</option>
              ))}
            </select>
          </div>
          <div>
            <label className="label">Assistant Mode</label>
            <select className="input !h-9 !text-[12.5px]" value={mode} onChange={e => setMode(e.target.value as Conversation['mode'])}>
              {MODES.map(m => <option key={m}>{m}</option>)}
            </select>
          </div>
          <div>
            <label className="label">Financial Year</label>
            <select className="input !h-9 !text-[12.5px]" value={s.financialYear} onChange={e => s.setYear(e.target.value)}>
              <option value="2026-27">FY 2026–27</option>
              <option value="2025-26">FY 2025–26</option>
            </select>
          </div>
          <label className="flex items-center justify-between pt-1 cursor-pointer select-none">
            <span className="text-[12px] font-medium text-ink-700 dark:text-ink-200 flex items-center gap-1.5">
              <Headphones size={14} className="text-primary-500" /> Auto Voice Replies
            </span>
            <input
              type="checkbox"
              checked={s.voiceAutoPlay}
              onChange={e => s.setVoiceAutoPlay(e.target.checked)}
              className="h-4 w-4 accent-primary-600"
            />
          </label>
        </div>
      </aside>

      {/* Main ChatGPT-style conversation panel */}
      <section className="card flex-1 flex flex-col min-h-0 overflow-hidden">
        {/* Top chat model / voice header */}
        <div className="border-b border-ink-200 dark:border-navy-600 px-4 lg:px-6 py-3 flex flex-wrap items-center justify-between gap-2 bg-white/60 dark:bg-navy-800/60">
          <div className="flex items-center gap-2.5">
            <span className="h-8 w-8 rounded-xl bg-navy-900 text-white flex items-center justify-center">
              <Sparkles size={15} className="text-primary-300" />
            </span>
            <div>
              <div className="flex items-center gap-2">
                <span className="text-[14px] font-bold text-ink-900 dark:text-white">Ask CA360</span>
                <Badge tone={s.geminiEnabled ? 'green' : 'blue'}>
                  {s.geminiEnabled ? 'Gemini + Workspace RAG' : 'Project & SQLite RAG'}
                </Badge>
                {s.elevenlabsEnabled && <Badge tone="teal">ElevenLabs Voice</Badge>}
              </div>
              <p className="text-[11px] text-ink-500">
                Grounded on {client?.name ?? 'workspace'} • FY {s.financialYear} • Subject to CA review
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            {speakingMsgId && (
              <button className="btn-secondary !h-8 !text-[12px] text-primary-600" onClick={stopSpeaking}>
                <VolumeX size={14} /> Stop {ttsEngine === 'elevenlabs' ? 'ElevenLabs' : 'Voice'}
              </button>
            )}
            <button
              onClick={() => s.setVoiceAutoPlay(!s.voiceAutoPlay)}
              className={`h-8 px-3 rounded-full text-[12px] font-semibold flex items-center gap-1.5 border transition ${
                s.voiceAutoPlay
                  ? 'bg-navy-900 text-white border-navy-900'
                  : 'bg-white dark:bg-navy-800 text-ink-600 dark:text-ink-200 border-ink-200 dark:border-navy-600'
              }`}
              title="Automatically read responses aloud with ElevenLabs voice"
            >
              <Volume2 size={13} /> {s.voiceAutoPlay ? 'Voice Mode: ON' : 'Voice Mode: OFF'}
            </button>
          </div>
        </div>

        {/* Scrollable ChatGPT-style thread */}
        <div ref={scrollRef} className="flex-1 overflow-y-auto px-4 lg:px-8 py-6">
          <div className="mx-auto max-w-3xl space-y-6">
            {(!conv || conv.messages.length === 0) && (
              <div className="py-8 text-center">
                <div className="h-14 w-14 rounded-2xl bg-navy-900 text-white flex items-center justify-center mx-auto shadow-soft">
                  <Bot size={26} className="text-primary-300" />
                </div>
                <h2 className="mt-4 text-[20px] font-bold text-ink-900 dark:text-white">
                  How can I help with {client?.name ?? 'your practice'} today?
                </h2>
                <p className="mt-1.5 text-[13px] text-ink-500 max-w-lg mx-auto">
                  Trained on your CA360 workspace records, GST reconciliations, missing document checklists, verified Indian tax notifications, and ElevenLabs voice synthesis.
                </p>

                <div className="mt-6 grid sm:grid-cols-2 gap-3 text-left">
                  {STARTER_CARDS.map(card => (
                    <button
                      key={card.title}
                      onClick={() => void send(card.prompt)}
                      className="rounded-xl border border-ink-200 dark:border-navy-600 bg-white dark:bg-navy-800/80 p-3.5 hover:border-primary-500 hover:shadow-soft transition group"
                    >
                      <div className="text-[13px] font-semibold text-ink-900 dark:text-white group-hover:text-primary-600">
                        {card.title}
                      </div>
                      <div className="text-[11.5px] text-ink-500 mt-0.5">{card.subtitle}</div>
                    </button>
                  ))}
                </div>
              </div>
            )}

            {conv?.messages.map(m => (
              <div key={m.id} className={`flex items-start gap-3 ${m.role === 'user' ? 'justify-end' : 'justify-start'}`}>
                {m.role === 'assistant' && (
                  <span className="h-8 w-8 rounded-full bg-navy-900 text-white flex items-center justify-center shrink-0 mt-0.5">
                    <Bot size={15} className="text-primary-300" />
                  </span>
                )}

                <div
                  className={
                    m.role === 'user'
                      ? 'max-w-[82%] rounded-2xl rounded-tr-sm bg-navy-900 text-white px-4 py-3 text-[13.5px] leading-relaxed'
                      : 'flex-1 max-w-[90%] rounded-2xl rounded-tl-sm bg-ink-100/80 dark:bg-navy-700/80 text-ink-900 dark:text-white px-4 py-3.5'
                  }
                >
                  {m.role === 'user' ? (
                    <p className="whitespace-pre-line">{m.text}</p>
                  ) : (
                    <>
                      <FormattedMessage text={m.text} />

                      {m.evidence && m.evidence.length > 0 && (
                        <div className="mt-3 pt-2.5 border-t border-black/10 dark:border-white/10">
                          <div className="text-[10.5px] font-semibold uppercase text-ink-500 dark:text-ink-300">Workspace Evidence</div>
                          <div className="mt-1.5 flex flex-wrap gap-1.5">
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

                      {m.citations && m.citations.length > 0 && (
                        <div className="mt-2.5 flex flex-wrap gap-1.5">
                          {m.citations.map((cit, idx) => (
                            <a
                              key={idx}
                              href={cit.url || 'https://cbic-gst.gov.in'}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="inline-flex items-center gap-1 rounded-full bg-emerald-50 dark:bg-navy-800 border border-emerald-200 dark:border-navy-600 px-2.5 py-1 text-[11px] font-medium text-emerald-700 dark:text-emerald-300 hover:underline"
                            >
                              {cit.document_type || cit.source} <ExternalLink size={11} />
                            </a>
                          ))}
                        </div>
                      )}

                      <div className="mt-3 pt-2 border-t border-black/5 dark:border-white/10 flex flex-wrap items-center gap-2">
                        <button
                          className="btn-ghost !h-7 !px-2 !text-[11.5px]"
                          onClick={() => void speak(m.id, m.text)}
                        >
                          {speakingMsgId === m.id ? <VolumeX size={13} /> : <Volume2 size={13} />}
                          {speakingMsgId === m.id ? 'Stop audio' : s.elevenlabsEnabled ? 'Speak (ElevenLabs)' : 'Read aloud'}
                        </button>
                        <button
                          className="btn-ghost !h-7 !px-2 !text-[11.5px]"
                          onClick={() => {
                            void navigator.clipboard?.writeText(m.text);
                            setCopiedId(m.id);
                            setTimeout(() => setCopiedId(null), 1500);
                          }}
                        >
                          {copiedId === m.id ? <Check size={13} className="text-emerald-600" /> : <Copy size={13} />}
                          {copiedId === m.id ? 'Copied' : 'Copy'}
                        </button>
                        {m.source && <span className="ml-auto text-[10.5px] text-ink-400">{m.source}</span>}
                      </div>
                    </>
                  )}
                </div>

                {m.role === 'user' && (
                  <span className="h-8 w-8 rounded-full bg-primary-600 text-white flex items-center justify-center shrink-0 mt-0.5">
                    <User size={15} />
                  </span>
                )}
              </div>
            ))}

            {busy && (
              <div className="flex items-start gap-3">
                <span className="h-8 w-8 rounded-full bg-navy-900 text-white flex items-center justify-center shrink-0">
                  <Bot size={15} className="text-primary-300" />
                </span>
                <div className="rounded-2xl bg-ink-100 dark:bg-navy-700 px-4 py-3 flex items-center gap-2">
                  <span className="flex gap-1">
                    {[0, 1, 2].map(i => (
                      <span key={i} className="h-2 w-2 rounded-full bg-primary-500 animate-bounce" style={{ animationDelay: `${i * 120}ms` }} />
                    ))}
                  </span>
                  <span className="text-[12px] text-ink-500">Checking workspace evidence…</span>
                </div>
              </div>
            )}
          </div>
        </div>

        {/* Bottom ChatGPT-style floating composer */}
        <div className="border-t border-ink-200 dark:border-navy-600 px-4 lg:px-8 py-3 bg-white/70 dark:bg-navy-800/70">
          <div className="mx-auto max-w-3xl">
            {micError && (
              <p className="mb-2 text-[12px] text-amber-700 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2">{micError}</p>
            )}
            {listening && (
              <p className="mb-2 text-[12px] text-primary-600 flex items-center gap-2">
                <span className="h-2.5 w-2.5 rounded-full bg-red-500 animate-pulse" />
                Listening ({voice})… speak clearly into your microphone.
              </p>
            )}
            {speakingMsgId && (
              <p className="mb-2 text-[12px] text-emerald-700 dark:text-emerald-300 flex items-center gap-2">
                <Volume2 size={14} className="animate-pulse" />
                Speaking response via {ttsEngine === 'elevenlabs' ? 'ElevenLabs AI Voice' : 'browser speech'}…
              </p>
            )}

            <div className="flex items-end gap-2 rounded-2xl border border-ink-200 dark:border-navy-600 bg-white dark:bg-navy-900 p-2 shadow-soft focus-within:border-primary-500 transition">
              <textarea
                value={input}
                onChange={e => setInput(e.target.value)}
                onKeyDown={e => {
                  if (e.key === 'Enter' && !e.shiftKey) {
                    e.preventDefault();
                    void send(input);
                  }
                }}
                placeholder={`Message Ask CA360 about ${client?.name ?? 'CA360 AI'}…`}
                className="flex-1 bg-transparent px-2 py-2 text-[13.5px] text-ink-900 dark:text-white placeholder:text-ink-400 focus:outline-none resize-none max-h-32"
                rows={1}
              />
              <select
                value={voice}
                onChange={e => setVoice(e.target.value)}
                className="hidden sm:block h-9 rounded-xl border border-ink-200 dark:border-navy-600 bg-ink-50 dark:bg-navy-800 text-[11.5px] px-2 text-ink-600 dark:text-ink-300"
                title="Voice recognition language"
              >
                <option value="en-IN">en-IN</option>
                <option value="ta-IN">ta-IN</option>
              </select>
              <button
                onClick={toggleMic}
                className={`h-9 w-9 rounded-xl flex items-center justify-center transition ${
                  listening
                    ? 'bg-red-500 text-white animate-pulse'
                    : 'bg-ink-100 dark:bg-navy-800 text-ink-700 dark:text-ink-200 hover:bg-ink-200'
                }`}
                title="Speak to Ask CA360"
              >
                <Mic size={17} />
              </button>
              {busy ? (
                <button
                  onClick={() => setBusy(false)}
                  className="h-9 px-3 rounded-xl bg-ink-200 dark:bg-navy-700 text-ink-800 dark:text-white flex items-center justify-center"
                  title="Stop waiting"
                >
                  <Square size={15} />
                </button>
              ) : (
                <button
                  onClick={() => void send(input)}
                  disabled={!input.trim()}
                  className="h-9 w-9 rounded-xl bg-navy-900 text-white disabled:opacity-40 flex items-center justify-center hover:bg-navy-800 transition"
                  title="Send message"
                >
                  <ArrowUp size={17} />
                </button>
              )}
            </div>
            <div className="mt-1.5 flex items-center justify-between text-[11px] text-ink-400 px-1">
              <span>Ask CA360 answers from verified project & SQLite workspace evidence only.</span>
              <span className="hidden sm:inline">Shift+Enter for new line</span>
            </div>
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
