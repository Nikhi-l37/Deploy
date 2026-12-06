import React, { useState, useEffect, useRef, useCallback, useMemo } from 'react';
import { Sparkles, X, Send, RefreshCw, Copy, Check, Trash2, AlertCircle, ShieldCheck } from 'lucide-react';
import { getProjectDisplayName } from '../../utils/helpers';

function renderInlineFormatting(text) {
  // Split inline `code` and **bold** safely as React nodes
  const parts = text.split(/(`[^`]+`|\*\*[^*]+\*\*)/g);
  return parts.map((part, idx) => {
    if (part.startsWith('`') && part.endsWith('`') && part.length >= 2) {
      return (
        <code key={idx} className="bg-[#0d1117] border border-[#30363d] text-[#79c0ff] px-1 py-0.5 rounded font-mono text-[11px]">
          {part.slice(1, -1)}
        </code>
      );
    }
    if (part.startsWith('**') && part.endsWith('**') && part.length >= 4) {
      return (
        <strong key={idx} className="font-semibold text-[#f0f6fc]">
          {part.slice(2, -2)}
        </strong>
      );
    }
    return <React.Fragment key={idx}>{part}</React.Fragment>;
  });
}

function FormattedMessage({ text }) {
  const [copiedBlock, setCopiedBlock] = useState(null);
  const blocks = (text || '').split(/(```[\s\S]*?```)/g);

  return (
    <div className="space-y-2 text-xs sm:text-[13px] leading-relaxed text-[#c9d1d9] break-words">
      {blocks.map((block, idx) => {
        if (block.startsWith('```') && block.endsWith('```')) {
          const inner = block.slice(3, -3);
          const firstNewline = inner.indexOf('\n');
          const lang = firstNewline !== -1 ? inner.slice(0, firstNewline).trim() : '';
          const code = firstNewline !== -1 ? inner.slice(firstNewline + 1) : inner;

          return (
            <div key={idx} className="bg-[#010409] border border-[#30363d] rounded-lg overflow-hidden my-1.5">
              <div className="bg-[#161b22] border-b border-[#30363d] px-3 py-1 flex items-center justify-between text-[10px] font-mono text-[#8b949e]">
                <span>{lang || 'code'}</span>
                <button
                  type="button"
                  onClick={() => {
                    navigator.clipboard.writeText(code.trim());
                    setCopiedBlock(idx);
                    setTimeout(() => setCopiedBlock(null), 1500);
                  }}
                  className="hover:text-[#f0f6fc] inline-flex items-center gap-1 cursor-pointer"
                >
                  {copiedBlock === idx ? <><Check className="w-3 h-3 text-[#3fb950]" /> Copied</> : <><Copy className="w-3 h-3" /> Copy</>}
                </button>
              </div>
              <pre className="p-3 overflow-x-auto font-mono text-[11px] text-[#e6edf3]">
                {code.trim()}
              </pre>
            </div>
          );
        }

        return (
          <div key={idx} className="space-y-1 whitespace-pre-wrap">
            {renderInlineFormatting(block)}
          </div>
        );
      })}
    </div>
  );
}

export default function AiAssistantDrawer({
  isOpen,
  onClose,
  selectedProject,
  projects,
  api,
  aiStatus,
  initialPrompt,
  onConsumedInitialPrompt
}) {
  const [contextProjectId, setContextProjectId] = useState(selectedProject?.id || '');
  const [messagesByKey, setMessagesByKey] = useState({});
  const [input, setInput] = useState('');
  const [isSending, setIsSending] = useState(false);
  const [error, setError] = useState(null);
  const scrollRef = useRef(null);

  // Sync default project selection when drawer opens
  useEffect(() => {
    if (isOpen && selectedProject?.id) {
      setContextProjectId(selectedProject.id);
    }
  }, [isOpen, selectedProject?.id]);

  const activeProject = projects.find(p => p.id === contextProjectId) || null;
  const chatKey = contextProjectId || 'general';
  const messages = useMemo(() => messagesByKey[chatKey] || [], [messagesByKey, chatKey]);

  const sendMessage = useCallback(async (rawText, targetProjectId = contextProjectId) => {
    const text = (rawText || '').trim();
    if (!text || isSending) return;

    const key = targetProjectId || 'general';
    const currentHistory = messagesByKey[key] || [];
    const userMsg = { role: 'user', text };

    setError(null);
    setMessagesByKey(prev => ({
      ...prev,
      [key]: [...(prev[key] || []), userMsg],
    }));
    setInput('');
    setIsSending(true);

    try {
      const res = await api.post('/ai/chat', {
        message: text,
        project_id: targetProjectId || null,
        history: currentHistory.slice(-10).map(m => ({ role: m.role, text: m.text })),
      });
      const reply = res.data?.reply || 'No response received.';
      const redactions = res.data?.redactions || 0;
      setMessagesByKey(prev => ({
        ...prev,
        [key]: [...(prev[key] || []), { role: 'assistant', text: reply, redactions }],
      }));
    } catch (err) {
      setError(err.response?.data?.detail || err.message || 'Could not reach AI Assistant.');
    } finally {
      setIsSending(false);
    }
  }, [api, contextProjectId, isSending, messagesByKey]);

  // Auto-send prompt when opened via "Diagnose with AI"
  useEffect(() => {
    if (isOpen && initialPrompt && aiStatus?.enabled) {
      const targetId = selectedProject?.id || contextProjectId;
      sendMessage(initialPrompt, targetId);
      onConsumedInitialPrompt?.();
    }
  }, [isOpen, initialPrompt, aiStatus?.enabled, selectedProject?.id, contextProjectId, sendMessage, onConsumedInitialPrompt]);

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [messages, isSending]);

  if (!isOpen) return null;

  const quickPrompts = [];
  if (activeProject?.last_deploy_status === 'ROLLED_BACK' || activeProject?.last_deploy_status === 'FAILED_KEPT_PREVIOUS') {
    quickPrompts.push('Why did my latest deploy fail and roll back? How do I fix it?');
  }
  if (Array.isArray(activeProject?.security_warnings) && activeProject.security_warnings.length > 0) {
    quickPrompts.push('How do I safely remove the leaked .env or API keys from GitHub?');
  }
  if (activeProject?.status === 'FAILED') {
    quickPrompts.push('Why did this deploy fail and how do I fix it?');
  }
  if (activeProject?.project_type === 'frontend') {
    quickPrompts.push('How do I connect this frontend to my backend API?');
  } else if (activeProject?.project_type === 'backend') {
    quickPrompts.push('Why could my backend return 500 or fail health check?');
  }
  if (quickPrompts.length < 3) {
    quickPrompts.push('How do environment variables and redeploys work on Deployat?');
  }

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-[#010409]/60 backdrop-blur-[2px]" onClick={onClose}>
      <aside
        className="w-full max-w-md h-full bg-[#0d1117] border-l border-[#30363d] flex flex-col shadow-2xl animate-fade-in"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="px-5 py-4 bg-[#161b22] border-b border-[#30363d] flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="w-8 h-8 rounded-lg bg-[#8957e5]/15 border border-[#8957e5]/40 flex items-center justify-center text-[#bc8cff] shrink-0">
              <Sparkles className="w-4 h-4" />
            </div>
            <div className="min-w-0">
              <h3 className="text-sm font-bold text-[#f0f6fc] truncate">Deployat AI Assistant</h3>
              <p className="text-[11px] text-[#8b949e] truncate">
                {aiStatus?.enabled ? `Powered by ${aiStatus.model || 'Gemini'}` : 'Not configured on server'}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-1.5">
            {messages.length > 0 && (
              <button
                type="button"
                onClick={() => setMessagesByKey(prev => ({ ...prev, [chatKey]: [] }))}
                title="Clear chat"
                className="p-1.5 text-[#8b949e] hover:text-[#f85149] rounded hover:bg-[#21262d] transition-colors cursor-pointer"
              >
                <Trash2 className="w-4 h-4" />
              </button>
            )}
            <button
              type="button"
              onClick={onClose}
              className="p-1.5 text-[#8b949e] hover:text-[#f0f6fc] rounded hover:bg-[#21262d] transition-colors cursor-pointer"
            >
              <X className="w-4.5 h-4.5" />
            </button>
          </div>
        </div>

        {/* Project Context Picker */}
        <div className="px-5 py-2.5 bg-[#161b22]/60 border-b border-[#30363d] flex items-center justify-between gap-2">
          <span className="text-[11px] font-medium text-[#8b949e] shrink-0">Project Context:</span>
          <select
            value={contextProjectId}
            onChange={(e) => { setContextProjectId(e.target.value); setError(null); }}
            className="flex-1 bg-[#0d1117] border border-[#30363d] text-[#f0f6fc] text-xs font-mono rounded-md px-2.5 py-1 focus:outline-none focus:border-[#58a6ff]"
          >
            <option value="">General Platform Help</option>
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {getProjectDisplayName(p)} · {(p.project_type || 'backend').toUpperCase()} ({p.status})
              </option>
            ))}
          </select>
        </div>

        {/* Messages */}
        <div ref={scrollRef} className="flex-1 overflow-y-auto p-4 space-y-4">
          {!aiStatus?.enabled ? (
            <div className="bg-[#d29922]/10 border border-[#d29922]/30 rounded-lg p-4 text-xs text-[#d29922] space-y-1.5">
              <div className="font-bold flex items-center gap-1.5">
                <AlertCircle className="w-4 h-4" /> AI Assistant is Disabled
              </div>
              <p className="text-[#c9d1d9]">
                Set <code className="bg-[#0d1117] px-1 py-0.5 rounded">GEMINI_API_KEY</code> in the backend <code className="bg-[#0d1117] px-1 py-0.5 rounded">.env</code> file and restart the server to enable AI diagnostics.
              </p>
            </div>
          ) : messages.length === 0 ? (
            <div className="space-y-4 py-4">
              <div className="bg-[#161b22] border border-[#30363d] rounded-xl p-4 space-y-2">
                <div className="text-xs font-semibold text-[#f0f6fc]">
                  {activeProject
                    ? `Ask anything about ${getProjectDisplayName(activeProject)}`
                    : 'Ask anything about deploying on Deployat'}
                </div>
                <p className="text-[11px] text-[#8b949e] leading-relaxed">
                  I can inspect your latest build logs, runtime crash logs, security scan alerts, rollback history, and env var names (secrets are always redacted).
                </p>
              </div>

              <div className="space-y-2">
                <div className="text-[11px] font-semibold uppercase tracking-wider text-[#8b949e]">
                  Suggested Questions
                </div>
                {quickPrompts.map((prompt, idx) => (
                  <button
                    key={idx}
                    type="button"
                    onClick={() => sendMessage(prompt)}
                    className="w-full text-left text-xs bg-[#161b22] hover:bg-[#21262d] border border-[#30363d] hover:border-[#8957e5]/60 text-[#c9d1d9] hover:text-[#f0f6fc] rounded-lg px-3 py-2.5 transition-colors cursor-pointer"
                  >
                    {prompt}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            messages.map((msg, idx) => (
              <div
                key={idx}
                className={`flex flex-col ${msg.role === 'user' ? 'items-end' : 'items-start'}`}
              >
                <div
                  className={`max-w-[92%] rounded-xl px-3.5 py-2.5 ${
                    msg.role === 'user'
                      ? 'bg-[#1f6feb]/20 border border-[#1f6feb]/40 text-[#f0f6fc] text-xs sm:text-[13px]'
                      : 'bg-[#161b22] border border-[#30363d]'
                  }`}
                >
                  {msg.role === 'user' ? (
                    <div className="whitespace-pre-wrap break-words">{msg.text}</div>
                  ) : (
                    <>
                      <FormattedMessage text={msg.text} />
                      {msg.redactions > 0 && (
                        <div className="mt-2 pt-1.5 border-t border-[#30363d] text-[10px] text-[#8b949e] flex items-center gap-1">
                          <ShieldCheck className="w-3 h-3 text-[#3fb950]" />
                          Masked {msg.redactions} secret(s) before sending to AI.
                        </div>
                      )}
                    </>
                  )}
                </div>
              </div>
            ))
          )}

          {isSending && (
            <div className="flex items-start">
              <div className="bg-[#161b22] border border-[#30363d] rounded-xl px-3.5 py-2.5 text-xs text-[#bc8cff] flex items-center gap-2">
                <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                Analyzing project logs & settings...
              </div>
            </div>
          )}

          {error && (
            <div className="bg-[#da3633]/10 border border-[#da3633]/40 rounded-lg p-3 text-xs text-[#f85149] flex items-start gap-2">
              <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
              <span>{error}</span>
            </div>
          )}
        </div>

        {/* Input */}
        <form
          onSubmit={(e) => { e.preventDefault(); sendMessage(input); }}
          className="p-4 bg-[#161b22] border-t border-[#30363d] space-y-2"
        >
          <div className="flex gap-2">
            <input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              disabled={!aiStatus?.enabled || isSending}
              placeholder={aiStatus?.enabled ? 'Ask about errors, env vars, ports...' : 'AI not configured'}
              className="input-field flex-1 text-xs sm:text-sm py-2"
            />
            <button
              type="submit"
              disabled={!aiStatus?.enabled || isSending || !input.trim()}
              className="btn btn-primary px-3.5 py-2 flex items-center justify-center shrink-0"
              title="Send message"
            >
              <Send className="w-4 h-4" />
            </button>
          </div>
          <p className="text-[10px] text-[#6e7681] flex items-center gap-1">
            <ShieldCheck className="w-3 h-3 text-[#3fb950]" />
            Env var values are never sent to AI — only key names and redacted logs.
          </p>
        </form>
      </aside>
    </div>
  );
}
