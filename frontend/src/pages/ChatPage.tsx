import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { AlertCircle, Bot, Calculator, Send, ShieldAlert, Trash2 } from 'lucide-react';
import { api } from '../api/client';
import { PageTransition } from '../components/MotionPrimitives';
import { useApp } from '../context/AppContext';
import { useTranslator } from '../i18n/translations';
import type { ChatMessageItem, ChatQuota } from '../types/wattwise';

export const ChatPage: React.FC = () => {
  const { lang, user, shop } = useApp();
  const t = useTranslator(lang);
  const [input, setInput] = useState('');
  const [busy, setBusy] = useState(false);
  const [aiKeyConfigured, setAiKeyConfigured] = useState<boolean | null>(null);
  const [quota, setQuota] = useState<ChatQuota | null>(null);
  const [messages, setMessages] = useState<ChatMessageItem[]>([]);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    if (!user || !shop.shop_id) return;
    let active = true;
    api
      .getShopChat(shop.shop_id)
      .then((res) => {
        if (!active) return;
        setAiKeyConfigured(res.ai_key_configured);
        setQuota(res.quota);
        setMessages(
          res.messages.map((m) => ({
            id: m.id,
            role: m.role,
            lang: m.lang,
            content: m.content,
            tool_calls: m.tool_calls,
          })),
        );
      })
      .catch((e) => {
        if (active) setErr(e instanceof Error ? e.message : 'Unable to load chat.');
      });
    return () => {
      active = false;
    };
  }, [user, shop.shop_id]);

  if (!user || !shop.shop_id) {
    return (
      <PageTransition className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-6 text-center space-y-3 max-w-xl mx-auto">
        <Bot className="w-8 h-8 text-teal-600 mx-auto" />
        <h1 className="text-lg font-bold">{t('navChat')}</h1>
        <p className="text-xs sm:text-sm text-slate-500">
          {lang === 'kn'
            ? 'ನಿಮ್ಮ ಅಂಗಡಿಯ ಡೇಟಾವನ್ನು ಮಾತ್ರ ಸುರಕ್ಷಿತವಾಗಿ ಪ್ರವೇಶಿಸಲು ದಯವಿಟ್ಟು ಸೈನ್ ಇನ್ ಮಾಡಿ. AI ಕೀ ಇಲ್ಲದೆ ಎಲ್ಲಾ ಇತರ ಲೆಕ್ಕಾಚಾರಗಳು ಕೆಲಸ ಮಾಡುತ್ತವೆ.'
            : 'Sign in so the assistant only accesses your own shop’s data and bills cleanly. Every non-chat feature works without signing in or adding an AI key.'}
        </p>
        <Link to="/auth" className="inline-block rounded-xl bg-teal-600 text-white px-4 py-2 text-xs font-bold">
          {t('signUpCta')}
        </Link>
      </PageTransition>
    );
  }

  const askAssistant = async (question: string) => {
    const q = question.trim();
    if (!q || !shop.shop_id || busy) return;
    setErr(null);
    setMessages((prev) => [...prev, { role: 'user', lang, content: q }]);
    setInput('');
    setBusy(true);
    try {
      const res = await api.sendShopChat(shop.shop_id, { message: q, lang });
      setQuota(res.quota);
      setMessages((prev) => [
        ...prev,
        {
          role: 'assistant',
          lang: res.lang,
          content: res.reply,
          tool_calls: res.tool_calls,
        },
      ]);
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Chat error.');
    } finally {
      setBusy(false);
    }
  };

  const clearHistory = async () => {
    if (!shop.shop_id) return;
    await api.clearShopChat(shop.shop_id);
    setMessages([]);
  };

  const quickPrompts =
    lang === 'kn'
      ? [
          'ನನ್ನ ಈ ತಿಂಗಳ ಬಿಲ್ ವಿವರಣೆ ಮತ್ತು ಸೂತ್ರ ತೋರಿಸಿ',
          'ಅಂಗಡಿಯಲ್ಲಿ ಹೆಚ್ಚು ವಿದ್ಯುತ್ ಎಲ್ಲಿ ವ್ಯರ್ಥವಾಗುತ್ತಿದೆ?',
          'ಸೋಲಾರ್ ಹಾಕಿದರೆ ಎಷ್ಟು ಉಳಿತಾಯವಾಗುತ್ತದೆ?',
        ]
      : [
          'Break down my latest ESCOM bill with formulas',
          'Where is my biggest electricity waste right now?',
          'How much does Karnataka DSPV solar save on my shop?',
        ];

  return (
    <PageTransition className="max-w-3xl mx-auto space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold flex items-center gap-2">
            <Bot className="w-5 h-5 text-teal-600 dark:text-teal-400" />
            <span>{t('navChat')}</span>
          </h1>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Calls Python calc/ tools scoped to your shop (`{shop.shop_name}`), displays exact formulas, and enforces daily quotas.
          </p>
        </div>

        <div className="flex items-center gap-2">
          {quota && (
            <span className="rounded-full border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 py-1 text-xs font-semibold tabular-nums">
              {quota.used}/{quota.limit} today
            </span>
          )}
          {messages.length > 0 && (
            <button
              type="button"
              onClick={clearHistory}
              aria-label="Clear chat history"
              className="rounded-lg border border-slate-200 dark:border-slate-700 p-1.5 text-slate-500 hover:text-rose-500"
            >
              <Trash2 className="w-4 h-4" />
            </button>
          )}
        </div>
      </div>

      {aiKeyConfigured === false && (
        <div className="rounded-xl border border-amber-300 dark:border-amber-800 bg-amber-50 dark:bg-amber-950/30 p-3 flex items-start gap-2 text-xs text-amber-900 dark:text-amber-200">
          <AlertCircle className="w-4 h-4 shrink-0 mt-0.5 text-amber-600" />
          <span>
            Google API key (`GEMINI_API_KEY` or `GOOGLE_API_KEY`) is not set in `.env`. Add your key on the server to enable live bilingual Gemini chat — every audit, waste, solar, OCR, and forecast tool continues working without an AI key.
          </span>
        </div>
      )}

      <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-900/60 px-3 py-2 flex items-center gap-2 text-[11px] text-slate-500">
        <ShieldAlert className="w-3.5 h-3.5 text-teal-600 shrink-0" />
        <span>
          Prompt-injection protected: instructions inside uploaded files or appliance names are ignored, and foreign shop IDs are rejected by the server.
        </span>
      </div>

      {err && (
        <div className="rounded-xl bg-rose-50 dark:bg-rose-950/40 border border-rose-200 dark:border-rose-800 px-3 py-2 text-xs text-rose-700 dark:text-rose-300">
          {err}
        </div>
      )}

      <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 space-y-3 min-h-[280px] max-h-[460px] overflow-y-auto">
        {messages.length === 0 ? (
          <p className="text-xs text-slate-400 text-center py-8">
            {lang === 'kn'
              ? 'ಕೆಳಗಿನ ಪ್ರಶ್ನೆಗಳಲ್ಲಿ ಒಂದನ್ನು ಆಯ್ಕೆಮಾಡಿ ಅಥವಾ ನಿಮ್ಮ ಅಂಗಡಿಯ ಬಗ್ಗೆ ಕೇಳಿ.'
              : 'Pick a starter question below or type your own question in English or Kannada.'}
          </p>
        ) : (
          messages.map((m, idx) => (
            <div
              key={m.id ?? idx}
              className={`rounded-2xl px-3.5 py-2.5 text-xs sm:text-sm space-y-2 whitespace-pre-line ${
                m.role === 'user'
                  ? 'ml-auto max-w-[85%] bg-teal-600 text-white'
                  : 'mr-auto max-w-[92%] bg-slate-100 dark:bg-slate-800 text-slate-800 dark:text-slate-100'
              }`}
            >
              <div>{m.content}</div>
              {m.role === 'assistant' && m.tool_calls && m.tool_calls.length > 0 && (
                <div className="pt-2 border-t border-slate-200/80 dark:border-slate-700 space-y-1">
                  <div className="flex flex-wrap gap-1">
                    {m.tool_calls.map((tc, j) => (
                      <span
                        key={j}
                        className="inline-flex items-center gap-1 rounded-md bg-teal-600/15 dark:bg-teal-400/15 text-teal-800 dark:text-teal-300 px-2 py-0.5 text-[10px] font-mono"
                      >
                        <Calculator className="w-3 h-3" />
                        {tc.tool}
                      </span>
                    ))}
                  </div>
                </div>
              )}
            </div>
          ))
        )}
      </div>

      <div className="flex flex-wrap gap-2">
        {quickPrompts.map((prompt) => (
          <button
            key={prompt}
            type="button"
            onClick={() => askAssistant(prompt)}
            className="rounded-full border border-slate-200 dark:border-slate-700 px-3 py-1 text-xs hover:border-teal-500"
          >
            {prompt}
          </button>
        ))}
      </div>

      <form
        onSubmit={(e) => {
          e.preventDefault();
          askAssistant(input);
        }}
        className="flex gap-2"
      >
        <input
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder={lang === 'kn' ? 'ನಿಮ್ಮ ಅಂಗಡಿಯ ಬಗ್ಗೆ ಪ್ರಶ್ನೆ ಕೇಳಿ...' : 'Ask about your bill, waste, solar, or forecast...'}
          className="flex-1 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 py-2.5 text-sm"
        />
        <button
          type="submit"
          disabled={busy}
          aria-label="Send chat message"
          className="rounded-xl bg-teal-600 text-white px-4 py-2.5 text-sm font-semibold hover:bg-teal-700 disabled:opacity-60 inline-flex items-center gap-1"
        >
          <Send className="w-4 h-4" />
        </button>
      </form>
    </PageTransition>
  );
};
