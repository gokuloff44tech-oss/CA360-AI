import {
  AlertCircle, ArrowLeft, Check, CheckCircle2, ClipboardCheck, Copy,
  ExternalLink, FileSpreadsheet, FileText, Landmark, Languages, Mic,
  Paperclip, Plus, Scale, Send, ShieldCheck, Sparkles, Square, Volume2, X,
} from 'lucide-react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { draftKey, useStore } from '@/store/useStore';
import { answerQuestion } from '@/lib/recon';
import { engagementChecklist } from '@/data/seed';
import { mapDocFromBackend, toBackendPeriod } from '@/lib/backendSync';
import { apiCall, apiDownloadBlob, apiUpload, validateFile } from '@/lib/service';
import { Modal } from '@/components/ui';
import type { ChatMessage } from '@/types';

const ELEVENLABS_VOICES = [
  { id: '21m00Tcm4TlvDq8ikWAM', name: 'Rachel (Calm & Clear)' },
  { id: 'EXAVITQu4vr4xnSDxMaL', name: 'Sarah (Warm & Natural)' },
  { id: 'FGY2WhTYpPnrIDTdsKH5', name: 'Laura (Empathetic)' },
  { id: 'AZnzlk1XvdvUeBnXmlld', name: 'Domi (Expressive)' },
];

/* Minimal typings for browser Web Speech API */
interface SpeechRecognitionAlternativeLike {
  transcript: string;
}
interface SpeechRecognitionResultLike {
  isFinal: boolean;
  0: SpeechRecognitionAlternativeLike;
}
interface SpeechRecognitionEventLike {
  resultIndex: number;
  results: ArrayLike<SpeechRecognitionResultLike>;
}
interface SpeechRecognitionLike {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  onresult: ((e: SpeechRecognitionEventLike) => void) | null;
  onerror: ((e: { error: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

function CA360Avatar({
  size = 44,
  large = false,
  speaking = false,
  listening = false,
}: {
  size?: number;
  large?: boolean;
  speaking?: boolean;
  listening?: boolean;
}) {
  return (
    <div
      className={`ca360-avatar relative flex items-center justify-center flex-shrink-0 ${large ? 'ca360-avatar-large' : ''} ${speaking ? 'ca360-speaking' : ''} ${listening ? 'ca360-listening' : ''}`}
      style={{ width: size, height: size }}
      aria-label="Ask CA360 AI assistant"
    >
      <div className="ca360-avatar-ring" />
      <div className="ca360-hair" />
      <div className="ca360-face">
        <span className="ca360-brow left" />
        <span className="ca360-brow right" />
        <span className="ca360-eye left" />
        <span className="ca360-eye right" />
        <span className="ca360-mouth" />
      </div>
      <div className="ca360-shoulders"><span>CA</span></div>
      {(speaking || listening) && <div className="ca360-wave" />}
    </div>
  );
}

function stripMarkdownForSpeech(text: string): string {
  return text
    .replace(/\*\*(.*?)\*\*/g, '$1')
    .replace(/_(.*?)_/g, '$1')
    .replace(/`([^`]+)`/g, '$1')
    .replace(/^[-•#>\s]+/gm, '')
    .replace(/https?:\/\/\S+/g, '')
    .replace(/\s+/g, ' ')
    .trim();
}

function renderMessageBody(content: string) {
  return content.split('\n').map((line, j) => {
    const trimmed = line.trim();
    const parts = line.split(/(\*\*.*?\*\*|`[^`]+`)/g);
    const formatted = parts.map((part, k) => {
      if (part.startsWith('**') && part.endsWith('**')) return <strong key={k} className="font-bold text-white">{part.slice(2, -2)}</strong>;
      if (part.startsWith('`') && part.endsWith('`')) return <code key={k} className="px-1.5 py-0.5 rounded bg-black/35 text-cyan-200 text-xs">{part.slice(1, -1)}</code>;
      return <span key={k}>{part}</span>;
    });
    if (trimmed.startsWith('_') && trimmed.endsWith('_') && trimmed.length > 2) {
      return <span key={j} className="block text-xs italic text-cyan-100/75 mt-1">{trimmed.slice(1, -1)}</span>;
    }
    return (
      <span key={j} className="block min-h-[1.15em]">
        {formatted}
      </span>
    );
  });
}

export default function Assistant() {
  const s = useStore();
  const nav = useNavigate();
  const [chatLang, setChatLang] = useState<'en' | 'ta'>('en');
  const period = toBackendPeriod(s.taxMonth, s.financialYear);
  const [activeId, setActiveId] = useState('');
  useEffect(() => {
    const state = useStore.getState();
    const existing = state.conversations.find(c => c.clientId === state.selectedClientId && c.period === period);
    setActiveId(existing?.id ?? state.addConversation());
    setInput('');
    setAttachedFile(null);
  }, [s.selectedClientId, period]);
  const [input, setInput] = useState('');
  const [busy, setBusy] = useState(false);
  const [listening, setListening] = useState(false);
  const [speakingMsgId, setSpeakingMsgId] = useState<string | null>(null);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [attachedFile, setAttachedFile] = useState<File | null>(null);
  const [fileError, setFileError] = useState('');

  // Setup modal state
  const [setupOpen, setSetupOpen] = useState(false);
  const [setupTab, setSetupTab] = useState<'gemini' | 'elevenlabs'>('gemini');
  const [geminiInput, setGeminiInput] = useState('');
  const [elevenInput, setElevenInput] = useState('');
  const [voiceIdInput, setVoiceIdInput] = useState(s.elevenlabsVoiceId);
  const [testingStatus, setTestingStatus] = useState(false);
  const [setupFeedback, setSetupFeedback] = useState<{ success: boolean; message: string } | null>(null);

  const fileInputRef = useRef<HTMLInputElement>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const recogRef = useRef<SpeechRecognitionLike | null>(null);
  const pauseTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const voiceFinalRef = useRef('');
  const audioRef = useRef<HTMLAudioElement | null>(null);

  const client = s.clients.find(c => c.id === s.selectedClientId) ?? null;
  const conv = s.conversations.find(c => c.id === activeId && c.clientId === s.selectedClientId && c.period === period);
  const recon = s.reconResults[draftKey(s.selectedClientId, period)] ?? null;
  const voiceSupported = useMemo(
    () => typeof window !== 'undefined' && ('SpeechRecognition' in window || 'webkitSpeechRecognition' in window),
    [],
  );

  // Welcome message matching SAMAM style when thread is empty
  const displayMessages: ChatMessage[] = useMemo(() => {
    if (conv && conv.messages.length > 0) return conv.messages;
    return [
      {
        id: 'welcome',
        role: 'assistant',
        at: new Date().toISOString(),
        text:
          chatLang === 'ta'
            ? `வணக்கம்! நான் **Ask CA360**, உங்கள் CA மற்றும் வரி உதவியாளர். இந்தத் திட்டம், GST reconciliation, விடுபட்ட ஆவணங்கள் குறித்து எதையும் கேளுங்கள் அல்லது கீழே கோப்புகளை attach செய்யுங்கள்!`
            : `Hi! I'm **Ask CA360**, your AI Chartered Accountancy assistant grounded on this project & client workspace. Ask anything, tap the microphone to speak, or attach GST/PDF files below!`,
      },
    ];
  }, [conv, chatLang]);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' });
  }, [displayMessages.length, busy]);

  useEffect(() => {
    return () => {
      if (pauseTimerRef.current) clearTimeout(pauseTimerRef.current);
      if (audioRef.current) {
        audioRef.current.pause();
        audioRef.current = null;
      }
      if ('speechSynthesis' in window) window.speechSynthesis.cancel();
    };
  }, []);

  const stopSpeaking = useCallback(() => {
    if (audioRef.current) {
      audioRef.current.pause();
      audioRef.current = null;
    }
    if ('speechSynthesis' in window) window.speechSynthesis.cancel();
    setSpeakingMsgId(null);
  }, []);

  const speak = useCallback(
    async (msgId: string, rawText: string) => {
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
          const blob = await apiDownloadBlob('/api/assistant/tts', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ text: spokenText.slice(0, 700), voice_id: s.elevenlabsVoiceId }),
          });
          if (blob && blob.size > 0) {
            const url = URL.createObjectURL(blob);
            const audio = new Audio(url);
            audioRef.current = audio;
            audio.onended = () => {
              URL.revokeObjectURL(url);
              audioRef.current = null;
              setSpeakingMsgId(null);
            };
            audio.onerror = () => {
              URL.revokeObjectURL(url);
              audioRef.current = null;
              setSpeakingMsgId(null);
            };
            await audio.play();
            return;
          }
        } catch {
          setSpeakingMsgId(null);
        }
      }

      if ('speechSynthesis' in window) {
        const u = new SpeechSynthesisUtterance(spokenText);
        u.lang = chatLang === 'ta' ? 'ta-IN' : 'en-IN';
        u.rate = 0.96;
        u.onend = () => setSpeakingMsgId(null);
        u.onerror = () => setSpeakingMsgId(null);
        setSpeakingMsgId(msgId);
        window.speechSynthesis.speak(u);
      }
    },
    [chatLang, s.backendOnline, s.elevenlabsVoiceId, speakingMsgId, stopSpeaking],
  );

  const sendMessage = useCallback(
    async (rawQuestion: string) => {
      const q = rawQuestion.trim() || (attachedFile ? `Analyze this uploaded file: ${attachedFile.name}` : '');
      if (!q || busy || !conv) return;
      stopSpeaking();
      setFileError('');

      const fileToUpload = attachedFile;
      setAttachedFile(null);
      const userDisplay = fileToUpload ? `📎 ${fileToUpload.name}\n${q}` : q;
      const userMsg: ChatMessage = { id: `m${Date.now()}`, role: 'user', text: userDisplay, at: new Date().toISOString() };
      const updatedHistory = [...conv.messages, userMsg];
      s.updateConversation(conv.id, {
        messages: updatedHistory,
        title: conv.messages.length === 0 ? q.slice(0, 40) : conv.title,
        clientId: s.selectedClientId,
        period,
      });
      setInput('');
      setBusy(true);

      let uploadedDocId: string | undefined;
      if (fileToUpload && s.backendOnline) {
        try {
          const form = new FormData();
          form.append('client_id', s.selectedClientId);
          form.append('period', period);
          form.append('financial_year', s.financialYear);
          form.append('file', fileToUpload, fileToUpload.name);
          const up = await apiUpload<{ document?: Record<string, unknown>; canonical_status?: string; flags?: Array<{ message?: string }> }>(
            '/api/documents/upload',
            form,
          );
          if (up?.document) {
            uploadedDocId = String(up.document.id);
            const mapped = mapDocFromBackend(
              { ...up.document, canonical_status: up.canonical_status, flags: up.flags },
              s.financialYear,
            );
            if (!s.documents.some(d => d.id === mapped.id)) s.addDocument(mapped);
          }
        } catch (err) {
          setFileError(`File upload failed: ${(err as Error).message}`);
        }
      }

      let reply: ChatMessage | null = null;
      if (s.backendOnline) {
        try {
          const chat = await apiCall<{
            answer?: string;
            evidence_ids?: string[];
            citations?: Array<{ source: string; document_type?: string; provision?: string; url?: string }>;
            mode?: string;
          }>('/api/assistant/chat', {
            method: 'POST',
            body: JSON.stringify({
              client_id: s.selectedClientId,
              period: period,
              question: q,
              history: updatedHistory.slice(-6).map(m => ({ role: m.role, text: m.text })),
              attached_document_id: uploadedDocId,
            }),
          });
          if (chat?.answer) {
            reply = {
              id: `m${Date.now()}r`,
              role: 'assistant',
              text: chat.answer,
              at: new Date().toISOString(),
              evidence: (chat.evidence_ids ?? []).map(eid => ({ label: `Finding ${eid}`, kind: 'gst' as const, refId: eid })),
              citations: chat.citations,
              source:
                chat.mode === 'live_gemini'
                  ? 'Google Gemini • live'
                  : chat.mode === 'live_ai'
                    ? 'AI Gateway'
                    : 'Rule-based fallback',
            };
          }
          if (!reply) throw new Error('No answer received');
        } catch (err) {
          reply = { id: 'error' + Date.now(), role: 'assistant', at: new Date().toISOString(),
            text: err instanceof Error ? err.message : 'Assistant unavailable', source: 'Request failed' };
        }
      }

      if (!reply) {
        const local = answerQuestion(q, {
          client,
          recon,
          docs: s.documents.filter(d => d.clientId === s.selectedClientId).map(d => ({ category: d.category, status: d.status, fileName: d.fileName })),
          missingDocs: getMissing(s, client?.id ?? ''),
          tasks: s.tasks.filter(t => t.clientId === s.selectedClientId),
          audit: s.auditFindings,
        });
        reply = {
          id: `m${Date.now()}r`,
          role: 'assistant',
          text: local.text,
          at: new Date().toISOString(),
          evidence: local.evidence,
          source: local.source,
        };
      }

      const latestConv = useStore.getState().conversations.find(c => c.id === conv.id);
      s.updateConversation(conv.id, { messages: [...(latestConv?.messages ?? []), reply] });
      setBusy(false);
      if (useStore.getState().voiceAutoPlay && useStore.getState().selectedClientId === conv.clientId && toBackendPeriod(useStore.getState().taxMonth, useStore.getState().financialYear) === period) {
        await speak(reply.id, reply.text);
      }
    },
    [attachedFile, busy, client, conv, recon, s, speak, stopSpeaking, period],
  );

  const startListening = useCallback(() => {
    if (listening) {
      if (pauseTimerRef.current) clearTimeout(pauseTimerRef.current);
      recogRef.current?.stop();
      setListening(false);
      return;
    }
    const Ctor = window as unknown as {
      SpeechRecognition?: new () => SpeechRecognitionLike;
      webkitSpeechRecognition?: new () => SpeechRecognitionLike;
    };
    const Rec = Ctor.SpeechRecognition ?? Ctor.webkitSpeechRecognition;
    if (!Rec) return;
    if (pauseTimerRef.current) clearTimeout(pauseTimerRef.current);
    voiceFinalRef.current = '';
    const recog = new Rec();
    recogRef.current = recog;
    recog.lang = chatLang === 'ta' ? 'ta-IN' : 'en-IN';
    recog.continuous = true;
    recog.interimResults = true;
    recog.onresult = e => {
      let finalChunk = '';
      let interimChunk = '';
      for (let idx = e.resultIndex; idx < e.results.length; idx += 1) {
        const transcript = e.results[idx]?.[0]?.transcript ?? '';
        if (e.results[idx]?.isFinal) finalChunk += `${transcript} `;
        else interimChunk += transcript;
      }
      if (finalChunk.trim()) voiceFinalRef.current = `${voiceFinalRef.current} ${finalChunk}`.trim();
      const combined = `${voiceFinalRef.current} ${interimChunk}`.trim();
      setInput(combined);
      if (pauseTimerRef.current) clearTimeout(pauseTimerRef.current);
      if (combined) {
        pauseTimerRef.current = setTimeout(() => {
          const toSend = voiceFinalRef.current.trim() || combined;
          if (toSend) {
            recog.stop();
            voiceFinalRef.current = '';
            setInput('');
            void sendMessage(toSend);
          }
        }, 1400);
      }
    };
    recog.onerror = () => setListening(false);
    recog.onend = () => setListening(false);
    try {
      recog.start();
      setListening(true);
    } catch {
      setListening(false);
    }
  }, [chatLang, listening, sendMessage]);

  const segments = chatLang === 'ta'
    ? [
        ['CA360 பற்றி', 'CA360 AI என்றால் என்ன?', Sparkles],
        ['GST ஒப்பீடு', 'Which invoices require attention?', Scale],
        ['Scenario A/B/C', 'Walk through Scenario A, B, and C', FileSpreadsheet],
        ['Duplicate Check', 'How does duplicate detection work?', Copy],
        ['விடுபட்ட ஆவணங்கள்', 'Which documents are missing?', FileText],
        ['Audit Checks', 'What checks does Audit & Verification run?', ShieldCheck],
        ['CA Review', 'How does the CA review workflow work?', ClipboardCheck],
        ['GST விதிகள் (IMS)', 'How does IMS affect GSTR-3B ITC claims?', Landmark],
      ] as const
    : [
        ['About CA360 AI', 'What is CA360 AI and how does it help CA firms?', Sparkles],
        ['GST Recon', 'Explain the INR 500 discrepancy and which invoices require attention.', Scale],
        ['Scenarios A/B/C', 'Walk through Scenario A, B, and C for Kovai Precision', FileSpreadsheet],
        ['Duplicate Check', 'How does duplicate detection work?', Copy],
        ['Missing Docs', 'Which documents are missing?', FileText],
        ['Audit Checks', 'What checks does Audit & Verification run?', ShieldCheck],
        ['Human Review', 'How does the CA review workflow work?', ClipboardCheck],
        ['GST IMS Rules', 'How does IMS affect GSTR-3B ITC claims?', Landmark],
      ] as const;

  const handleTestKey = async () => {
    setTestingStatus(true);
    setSetupFeedback(null);
    try {
      const endpoint = setupTab === 'gemini' ? '/api/assistant/test-gemini' : '/api/assistant/test-elevenlabs';
      const keyVal = setupTab === 'gemini' ? geminiInput : elevenInput;
      const res = await apiCall<{ success: boolean; message: string }>(endpoint, {
        method: 'POST',
        body: JSON.stringify({ api_key: keyVal }),
      });
      if (res) setSetupFeedback(res);
    } catch (err) {
      setSetupFeedback({ success: false, message: (err as Error).message });
    }
    setTestingStatus(false);
  };

  const handleSaveSetup = async () => {
    setTestingStatus(true);
    setSetupFeedback(null);
    try {
      const payload =
        setupTab === 'gemini'
          ? { gemini_api_key: geminiInput }
          : { elevenlabs_api_key: elevenInput || undefined, elevenlabs_voice_id: voiceIdInput };
      await apiCall('/api/assistant/configure', {
        method: 'POST',
        body: JSON.stringify(payload),
      });
      if (setupTab === 'elevenlabs') s.setElevenlabsVoiceId(voiceIdInput);
      await s.syncWorkspace();
      setSetupFeedback({ success: true, message: 'Saved securely to backend runtime (.env).' });
      if (setupTab === 'gemini') setGeminiInput('');
      if (setupTab === 'elevenlabs') setElevenInput('');
    } catch (err) {
      setSetupFeedback({ success: false, message: (err as Error).message });
    }
    setTestingStatus(false);
  };

  const activeSpeaking = Boolean(speakingMsgId);

  return (
    <div className="fixed inset-0 z-[100] flex flex-col bg-[#071025] text-white overflow-hidden" style={{ height: '100dvh', width: '100vw' }}>
      {/* SAMAM-style Gradient Header Bar */}
      <div className="flex items-center justify-between bg-gradient-to-r from-[#080d24] via-[#25105d] to-[#063d55] px-4 py-3 flex-shrink-0 border-b border-white/10">
        <div className="flex items-center gap-2 sm:gap-3 min-w-0">
          <button
            onClick={() => { stopSpeaking(); nav('/app'); }}
            className="flex-shrink-0 p-2 rounded-xl bg-white/10 hover:bg-white/20 text-white"
            aria-label="Back to Workspace"
            title="Back to Workspace"
          >
            <ArrowLeft size={19} />
          </button>
          <CA360Avatar size={44} large speaking={activeSpeaking} listening={listening} />
          <div className="min-w-0">
            <p className="font-black text-white text-base leading-none truncate">Ask CA360</p>
            <p className="text-cyan-100/75 text-[11.5px] mt-1 truncate">
              {client?.name ?? 'CA Workspace'} • GST • Audit • Guidance
            </p>
          </div>
        </div>

        <div className="flex items-center gap-1.5 sm:gap-2 flex-shrink-0">
          <select
            value={s.selectedClientId}
            onChange={e => s.setClient(e.target.value)}
            className="hidden md:block px-2.5 py-1.5 rounded-lg bg-white/10 border border-white/15 text-xs text-cyan-100 focus:outline-none"
            title="Switch active client"
          >
            {s.clients.filter(c => c.status !== 'Archived').map(c => (
              <option key={c.id} value={c.id} className="bg-[#09152e] text-white">{c.name}</option>
            ))}
          </select>

          <button
            type="button"
            onClick={() => {
              setSetupFeedback(null);
              setVoiceIdInput(s.elevenlabsVoiceId);
              setSetupOpen(true);
            }}
            className={`px-2.5 py-1.5 rounded-lg text-[11px] font-bold transition-all flex items-center gap-1 ${
              s.geminiEnabled || s.elevenlabsEnabled
                ? 'bg-gradient-to-r from-violet-500/25 to-cyan-500/25 text-cyan-200 ring-1 ring-cyan-400/40'
                : 'bg-white/10 text-white/80 hover:bg-white/20'
            }`}
          >
            <Sparkles size={12} className="text-cyan-300" />
            <span className="hidden sm:inline">
              {s.geminiEnabled && s.elevenlabsEnabled ? 'AI + Voice Active' : 'Connect AI / Voice'}
            </span>
          </button>

          <button
            onClick={() => {
              if (activeSpeaking) stopSpeaking();
              s.setVoiceAutoPlay(!s.voiceAutoPlay);
            }}
            className={`px-2.5 py-1.5 rounded-lg text-[11px] font-bold transition ${
              s.voiceAutoPlay
                ? 'bg-violet-400/20 text-violet-200 ring-1 ring-violet-300/40'
                : 'bg-white/10 text-white/70'
            }`}
          >
            <Volume2 size={13} className="inline mr-1" />
            {s.voiceAutoPlay ? (s.elevenlabsEnabled ? 'ElevenLabs On' : 'Voice On') : 'Voice Off'}
          </button>

          <button
            onClick={() => setChatLang(chatLang === 'en' ? 'ta' : 'en')}
            className="flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-white/10 hover:bg-white/20 text-white text-xs font-medium"
          >
            <Languages size={14} /> {chatLang === 'en' ? 'தமிழ்' : 'English'}
          </button>

          <button
            onClick={() => {
              const id = s.addConversation();
              setActiveId(id);
            }}
            className="hidden sm:flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-white/10 hover:bg-white/20 text-white text-xs font-medium"
            title="Start new chat"
          >
            <Plus size={14} /> New
          </button>

          <button
            onClick={() => { stopSpeaking(); nav('/app'); }}
            className="p-1.5 rounded-lg bg-white/10 hover:bg-white/20 text-white"
            aria-label="Close Ask CA360"
          >
            <X size={18} />
          </button>
        </div>
      </div>

      {/* SAMAM-style Center Hero Animated Voice Stage */}
      {(conv?.messages.length ?? 0) === 0 && (
        <div className="ca360-center-stage flex-shrink-0">
          <div className="ca360-orbit ca360-orbit-one" />
          <div className="ca360-orbit ca360-orbit-two" />
          <div className="ca360-center-avatar">
            <CA360Avatar size={150} large speaking={activeSpeaking} listening={listening} />
          </div>
          <div className="ca360-status">
            {listening
              ? chatLang === 'ta' ? 'CA360 கேட்கிறார்…' : 'CA360 is listening…'
              : activeSpeaking
                ? s.elevenlabsEnabled ? 'CA360 speaking (ElevenLabs AI)…' : 'CA360 is speaking…'
                : chatLang === 'ta' ? 'CA360 உடன் பேசுங்கள்' : 'Talk with CA360'}
          </div>
          <div className="flex items-center justify-center gap-3 mt-3 relative z-[3]">
            {voiceSupported && (
              <button
                onClick={startListening}
                className={`ca360-mic-button ${listening ? 'active' : ''}`}
                aria-label={listening ? 'Stop listening' : 'Speak to CA360'}
              >
                {listening ? <Square size={20} /> : <Mic size={22} />}
              </button>
            )}
            {activeSpeaking && (
              <button onClick={stopSpeaking} className="ca360-stop-button" aria-label="Stop speech">
                <Square size={17} />
              </button>
            )}
          </div>
        </div>
      )}

      {/* Horizontal Quick Knowledge Segment Pills */}
      <div className="px-4 pt-2.5 pb-2 bg-[#08142b] border-b border-white/10 flex-shrink-0">
        <div className="flex gap-2 overflow-x-auto pb-1 no-scrollbar max-w-5xl mx-auto">
          {segments.map(([label, prompt, Icon]) => (
            <button
              key={label}
              onClick={() => void sendMessage(prompt)}
              className="flex-shrink-0 inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-white/[.05] ring-1 ring-white/10 hover:bg-cyan-400/10 hover:ring-cyan-300/30 text-xs font-semibold text-slate-200 transition-all"
            >
              <Icon size={14} className="text-cyan-300" /> {label}
            </button>
          ))}
        </div>
      </div>

      {/* Conversation Thread */}
      <div ref={scrollRef} className="flex-1 overflow-y-auto px-4 py-4 space-y-3.5 bg-[#061022]">
        <div className="max-w-4xl mx-auto space-y-3.5">
          {displayMessages.map((msg, idx) => (
            <div key={msg.id} className={`flex ${msg.role === 'user' ? 'justify-end' : 'justify-start'}`}>
              {msg.role === 'assistant' && (
                <CA360Avatar size={34} speaking={speakingMsgId === msg.id || (activeSpeaking && idx === displayMessages.length - 1)} />
              )}
              <div
                className={`max-w-[84%] px-4 py-3 rounded-2xl text-sm leading-relaxed ${
                  msg.role === 'user'
                    ? 'bg-gradient-to-r from-violet-600 to-cyan-500 text-white rounded-br-md ml-2 shadow-md whitespace-pre-line'
                    : 'bg-white/[.07] text-slate-100 rounded-bl-md ml-2 border border-white/10 shadow-sm'
                }`}
              >
                {msg.role === 'user' ? msg.text : renderMessageBody(msg.text)}

                {msg.evidence && msg.evidence.length > 0 && (
                  <div className="mt-2.5 pt-2 border-t border-white/10 flex flex-wrap gap-1.5">
                    {msg.evidence.map((ev, k) => (
                      <button
                        key={k}
                        onClick={() => { stopSpeaking(); nav(ev.kind === 'gst' ? '/app/gst' : ev.kind === 'doc' ? '/app/documents' : '/app/tasks'); }}
                        className="rounded-full bg-white/10 border border-cyan-400/30 px-2.5 py-0.5 text-[11px] font-semibold text-cyan-200 hover:bg-cyan-500/20"
                      >
                        {ev.label} ↗
                      </button>
                    ))}
                  </div>
                )}

                {msg.citations && msg.citations.length > 0 && (
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {msg.citations.map((cit, k) => (
                      <a
                        key={k}
                        href={cit.url || 'https://cbic-gst.gov.in'}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 border border-emerald-400/30 px-2.5 py-0.5 text-[11px] text-emerald-200 hover:underline"
                      >
                        {cit.document_type || cit.source} <ExternalLink size={10} />
                      </a>
                    ))}
                  </div>
                )}

                {msg.role === 'assistant' && msg.id !== 'welcome' && (
                  <div className="mt-2 pt-1.5 border-t border-white/10 flex items-center gap-3 text-[11px] text-slate-400">
                    <button onClick={() => void speak(msg.id, msg.text)} className="hover:text-cyan-300 inline-flex items-center gap-1">
                      <Volume2 size={12} /> {speakingMsgId === msg.id ? 'Stop' : 'Speak'}
                    </button>
                    <button
                      onClick={() => {
                        void navigator.clipboard?.writeText(msg.text);
                        setCopiedId(msg.id);
                        setTimeout(() => setCopiedId(null), 1500);
                      }}
                      className="hover:text-cyan-300 inline-flex items-center gap-1"
                    >
                      {copiedId === msg.id ? <Check size={12} className="text-emerald-400" /> : <Copy size={12} />}
                      {copiedId === msg.id ? 'Copied' : 'Copy'}
                    </button>
                    {msg.source && <span className="ml-auto text-[10px] text-slate-500">{msg.source}</span>}
                  </div>
                )}
              </div>
            </div>
          ))}

          {busy && (
            <div className="flex items-center gap-2">
              <CA360Avatar size={34} speaking={activeSpeaking} />
              <div className="bg-white/[.07] border border-white/10 rounded-2xl rounded-bl-md px-4 py-3 flex gap-1.5">
                <span className="w-2 h-2 rounded-full bg-cyan-300 animate-bounce" />
                <span className="w-2 h-2 rounded-full bg-violet-400 animate-bounce" style={{ animationDelay: '0.15s' }} />
                <span className="w-2 h-2 rounded-full bg-fuchsia-400 animate-bounce" style={{ animationDelay: '0.3s' }} />
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Bottom Chatbox Input Bar WITH File Attach + Input + Mic + Send */}
      <div className="border-t border-white/10 bg-[#07152c] px-3 py-2.5 flex-shrink-0">
        <div className="max-w-4xl mx-auto">
          {fileError && <p className="mb-1.5 text-xs text-rose-300">{fileError}</p>}
          {attachedFile && (
            <div className="mb-2 inline-flex items-center gap-2 rounded-xl bg-cyan-500/15 border border-cyan-400/30 px-3 py-1.5 text-xs text-cyan-200">
              <Paperclip size={13} />
              <span>{attachedFile.name} ({(attachedFile.size / 1024).toFixed(1)} KB)</span>
              <button onClick={() => setAttachedFile(null)} className="hover:text-white" aria-label="Remove file"><X size={13} /></button>
            </div>
          )}

          <form
            onSubmit={e => {
              e.preventDefault();
              void sendMessage(input);
            }}
            className="flex items-center gap-2"
          >
            <input
              ref={fileInputRef}
              type="file"
              accept=".pdf,.csv,.xlsx,.xls,.txt,.json,.jpg,.jpeg,.png"
              hidden
              onChange={e => {
                const f = e.target.files?.[0];
                e.target.value = '';
                if (!f) return;
                const err = validateFile(f);
                if (err) {
                  setFileError(err);
                  return;
                }
                setFileError('');
                setAttachedFile(f);
              }}
            />
            <button
              type="button"
              onClick={() => fileInputRef.current?.click()}
              className="flex-shrink-0 w-11 h-11 rounded-xl flex items-center justify-center bg-white/[.06] border border-white/10 hover:bg-white/[.12] text-cyan-200 transition"
              title="Add CSV, Excel, PDF or image file"
              aria-label="Add file"
            >
              <Paperclip size={18} />
            </button>

            <input
              value={input}
              onChange={e => setInput(e.target.value)}
              placeholder={
                listening
                  ? chatLang === 'en' ? 'Listening… speak now' : 'கேட்கிறேன்… பேசுங்கள்'
                  : attachedFile
                    ? `Ask a question about ${attachedFile.name}…`
                    : chatLang === 'en'
                      ? 'Ask anything about CA360, GST, clients, or attach a file…'
                      : 'CA360, GST அல்லது கோப்பு பற்றி எதையும் கேளுங்கள்…'
              }
              className="flex-1 px-4 py-3 rounded-xl border border-white/10 bg-white/[.05] text-sm text-white placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-cyan-300/30 focus:border-cyan-300/40"
            />

            {voiceSupported && (
              <button
                type="button"
                onClick={startListening}
                className={`flex-shrink-0 w-11 h-11 rounded-xl flex items-center justify-center border text-white transition ${
                  listening ? 'bg-fuchsia-600/80 border-fuchsia-300/40 animate-pulse' : 'bg-white/[.06] border-white/10 hover:bg-white/[.12]'
                }`}
                aria-label={listening ? 'Stop voice input' : 'Start voice input'}
              >
                <Mic size={18} />
              </button>
            )}

            <button
              type="submit"
              disabled={busy || (!input.trim() && !attachedFile)}
              className="flex-shrink-0 w-11 h-11 rounded-xl bg-gradient-to-r from-violet-600 to-cyan-500 text-white flex items-center justify-center shadow-lg disabled:opacity-40 disabled:cursor-not-allowed"
              aria-label="Send message"
            >
              <Send size={18} />
            </button>
          </form>
        </div>
      </div>

      {/* SAMAM-style Bottom Status Strip */}
      <div className="px-4 py-2 bg-[#050b19] text-[10.5px] text-slate-400 flex items-center justify-between flex-shrink-0">
        <span>
          {s.geminiEnabled
            ? s.elevenlabsEnabled ? '✨ Gemini 3.5 Flash Live • 🎙️ ElevenLabs Voice Active' : '✨ Gemini 3.5 Flash Grounded'
            : 'CA360 Trained Project Knowledge • Connect Gemini Key in AI / Voice Setup'}
        </span>
        <span className="inline-flex items-center gap-1">Verify with Partner CA before statutory filing</span>
      </div>

      {/* SAMAM-style AI & Voice Setup Modal */}
      <Modal
        open={setupOpen}
        onClose={() => setSetupOpen(false)}
        title="Ask CA360 AI & Voice Setup"
        width="max-w-lg"
      >
        <div className="flex gap-2 border-b border-ink-200 dark:border-navy-600 pb-3 mb-4">
          <button
            onClick={() => { setSetupTab('gemini'); setSetupFeedback(null); }}
            className={`px-3 h-8 rounded-lg text-[12.5px] font-semibold flex items-center gap-1.5 ${setupTab === 'gemini' ? 'bg-navy-900 text-white' : 'bg-ink-100 dark:bg-navy-700 text-ink-700 dark:text-ink-200'}`}
          >
            <Sparkles size={13} /> Google Gemini {s.geminiEnabled && '✓'}
          </button>
          <button
            onClick={() => { setSetupTab('elevenlabs'); setSetupFeedback(null); }}
            className={`px-3 h-8 rounded-lg text-[12.5px] font-semibold flex items-center gap-1.5 ${setupTab === 'elevenlabs' ? 'bg-navy-900 text-white' : 'bg-ink-100 dark:bg-navy-700 text-ink-700 dark:text-ink-200'}`}
          >
            <Volume2 size={13} /> ElevenLabs Voice {s.elevenlabsEnabled && '✓'}
          </button>
        </div>

        {setupTab === 'gemini' ? (
          <div className="space-y-3 text-[13px] text-ink-900 dark:text-white">
            <p className="text-ink-600 dark:text-ink-300">
              Status: <strong>{s.geminiEnabled ? 'Google Gemini 3.5 Flash Active' : 'Using CA360 Trained Project RAG'}</strong>
            </p>
            <div>
              <label className="label">Google AI Studio API Key</label>
              <input
                type="password"
                className="input"
                placeholder="Paste Google AI Studio key..."
                value={geminiInput}
                onChange={e => setGeminiInput(e.target.value)}
              />
            </div>
            <div className="flex flex-wrap gap-2">
              <button className="btn-secondary" disabled={testingStatus || !geminiInput.trim()} onClick={handleTestKey}>
                {testingStatus ? 'Testing…' : 'Test Connection'}
              </button>
              <button className="btn-primary" disabled={testingStatus || !geminiInput.trim()} onClick={handleSaveSetup}>
                Save Key to Backend
              </button>
            </div>
          </div>
        ) : (
          <div className="space-y-3 text-[13px] text-ink-900 dark:text-white">
            <p className="text-ink-600 dark:text-ink-300">
              Status: <strong>{s.elevenlabsEnabled ? 'ElevenLabs Voice Connected' : 'Not configured yet'}</strong>
            </p>
            <div>
              <label className="label">Voice Persona</label>
              <select className="input" value={voiceIdInput} onChange={e => setVoiceIdInput(e.target.value)}>
                {ELEVENLABS_VOICES.map(v => <option key={v.id} value={v.id}>{v.name}</option>)}
              </select>
            </div>
            <div>
              <label className="label">ElevenLabs API Key (optional update)</label>
              <input
                type="password"
                className="input"
                placeholder={s.elevenlabsEnabled ? 'Active on backend (leave blank to keep)' : 'sk_...'}
                value={elevenInput}
                onChange={e => setElevenInput(e.target.value)}
              />
            </div>
            <div className="flex flex-wrap gap-2">
              {elevenInput.trim() && (
                <button className="btn-secondary" disabled={testingStatus} onClick={handleTestKey}>
                  Test Quota
                </button>
              )}
              <button
                className="btn-secondary"
                onClick={() => void speak('sample-test', 'Hello! I am Ask CA360, ready to assist your Chartered Accountancy practice.')}
              >
                <Volume2 size={14} /> Test Sample Voice
              </button>
              <button className="btn-primary" disabled={testingStatus} onClick={handleSaveSetup}>
                Save Voice Settings
              </button>
            </div>
          </div>
        )}

        {setupFeedback && (
          <div className={`mt-4 rounded-xl px-3.5 py-2.5 text-[12.5px] flex items-center gap-2 ${setupFeedback.success ? 'bg-emerald-50 text-emerald-800 border border-emerald-200' : 'bg-amber-50 text-amber-800 border border-amber-200'}`}>
            {setupFeedback.success ? <CheckCircle2 size={15} /> : <AlertCircle size={15} />}
            <span>{setupFeedback.message}</span>
          </div>
        )}
      </Modal>
    </div>
  );
}

function getMissing(s: ReturnType<typeof useStore.getState>, clientId: string): string[] {
  const docs = s.documents.filter(d => d.clientId === clientId && d.period === s.financialYear);
  const have = new Set(docs.map(d => d.category));
  return engagementChecklist.filter(c => !have.has(c));
}
