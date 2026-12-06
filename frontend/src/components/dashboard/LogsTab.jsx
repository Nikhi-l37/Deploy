import React, { useState, useEffect, useMemo } from 'react';
import { Terminal, Copy, Check, Sparkles, RefreshCw, Search, X } from 'lucide-react';
import { getProjectTypeBadge } from '../../utils/helpers';

export default function LogsTab({
  selectedProject,
  getProjectDisplayName,
  displayedLogs,
  handleCopyLogs,
  copiedLogs,
  logsContainerRef,
  handleLogsScroll,
  getLogColor,
  onDiagnoseWithAi,
  aiEnabled,
  onRefreshLogs
}) {
  const [searchQuery, setSearchQuery] = useState('');
  const [levelFilter, setLevelFilter] = useState('all');
  const [autoRefresh, setAutoRefresh] = useState(false);
  const [isRefreshing, setIsRefreshing] = useState(false);

  const projectStatus = selectedProject?.status;
  const isRunning = projectStatus === 'RUNNING';
  const isBuilding = projectStatus === 'BUILDING';

  useEffect(() => {
    if (!autoRefresh || !isRunning || !onRefreshLogs) return;
    const timer = setInterval(() => {
      onRefreshLogs();
    }, 5000);
    return () => clearInterval(timer);
  }, [autoRefresh, isRunning, onRefreshLogs]);

  const isErrorLine = (text = '') =>
    text.includes('FAILED') ||
    text.includes('Error:') ||
    text.includes('error:') ||
    text.includes('CRASH') ||
    text.includes('Deploy failed:');

  const errorCount = useMemo(
    () => displayedLogs.filter((l) => isErrorLine(l.log_text || '')).length,
    [displayedLogs]
  );

  const filteredLogs = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return displayedLogs.filter((log) => {
      const text = log.log_text || '';
      if (levelFilter === 'errors' && !isErrorLine(text)) return false;
      if (levelFilter === 'runtime' && !text.includes('[APP]')) return false;
      if (levelFilter === 'build' && text.includes('[APP]')) return false;
      if (q && !text.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [displayedLogs, levelFilter, searchQuery]);

  if (!selectedProject) return null;

  const handleManualRefresh = async () => {
    if (!onRefreshLogs || isRefreshing) return;
    setIsRefreshing(true);
    try {
      await onRefreshLogs();
    } finally {
      setIsRefreshing(false);
    }
  };

  // Parses [15:19:11] [BUILD] ... into structured columns
  const parseLogLine = (logText) => {
    if (!logText) return { timestamp: null, tag: null, message: '' };
    const match = logText.match(/^\[(\d{2}:\d{2}:\d{2})\]\s*(?:\[([A-Z_]+)\]\s*)?(.*)$/);
    if (match) {
      return {
        timestamp: match[1],
        tag: match[2] || null,
        message: match[3] || ''
      };
    }
    return { timestamp: null, tag: null, message: logText };
  };

  return (
    <div className="space-y-4 animate-fade-in max-w-6xl">
      
      {/* 1. HEADER & SESSION SELECTOR */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h2 className="text-xl font-bold text-[#f0f6fc] tracking-tight flex items-center gap-2">
            <Terminal className="w-5 h-5 text-[#58a6ff]" />
            Logs
          </h2>
          <p className="text-xs text-[#8b949e] mt-0.5">Streaming build output and runtime container logs in real time.</p>
        </div>
      </div>

      {/* 2. MODERN TERMINAL LOG STREAM */}
      <div className="flex flex-col bg-[#0d1117] border border-[#30363d] rounded-xl overflow-hidden shadow-sm h-[calc(100vh-220px)] min-h-[520px]">
        
        {/* Sleek Terminal Toolbar */}
        <div className="bg-[#161b22] border-b border-[#30363d] px-4 py-2.5 flex flex-wrap items-center justify-between gap-2 shrink-0">
          <div className="flex items-center gap-3">
            <span className="text-xs font-mono font-semibold text-[#f0f6fc] flex items-center gap-2">
              <span className={`w-2 h-2 rounded-full ${isBuilding ? 'bg-[#58a6ff] animate-ping' : isRunning ? 'bg-[#3fb950]' : 'bg-[#8b949e]'}`} />
              {getProjectDisplayName(selectedProject)}
              <span className={`text-[10px] font-mono uppercase font-bold px-1.5 py-0.2 rounded border ${getProjectTypeBadge(selectedProject.project_type)}`}>
                {selectedProject.project_type || 'backend'}
              </span>
              <span className="text-[#8b949e] font-normal font-sans">
                ({filteredLogs.length}{filteredLogs.length !== displayedLogs.length ? ` / ${displayedLogs.length}` : ''} lines)
              </span>
            </span>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {onRefreshLogs && (
              <button
                type="button"
                onClick={handleManualRefresh}
                disabled={isRefreshing}
                className="px-2.5 py-1 text-xs font-mono text-[#8b949e] hover:text-[#f0f6fc] rounded bg-[#0d1117] hover:bg-[#21262d] border border-[#30363d] transition-colors cursor-pointer inline-flex items-center gap-1.5 disabled:opacity-60"
                title="Fetch latest runtime and build logs"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${isRefreshing ? 'animate-spin' : ''}`} />
                <span>Refresh</span>
              </button>
            )}
            {isRunning && onRefreshLogs && (
              <button
                type="button"
                onClick={() => setAutoRefresh((prev) => !prev)}
                className={`px-2.5 py-1 text-xs font-mono rounded border transition-colors cursor-pointer inline-flex items-center gap-1.5 ${
                  autoRefresh
                    ? 'bg-[#238636]/20 text-[#3fb950] border-[#238636]/50'
                    : 'bg-[#0d1117] text-[#8b949e] hover:text-[#f0f6fc] border-[#30363d]'
                }`}
                title="Auto-refresh runtime logs every 5 seconds"
              >
                <span className={`w-1.5 h-1.5 rounded-full ${autoRefresh ? 'bg-[#3fb950] animate-pulse' : 'bg-[#6e7681]'}`} />
                <span>Live 5s</span>
              </button>
            )}
            {aiEnabled && (
              <button
                type="button"
                onClick={() => onDiagnoseWithAi?.('Explain the latest build/runtime logs and tell me if there are any issues or fixes needed.')}
                className="px-2.5 py-1 text-xs font-semibold text-[#bc8cff] hover:text-[#f0f6fc] rounded bg-[#8957e5]/15 hover:bg-[#8957e5]/30 border border-[#8957e5]/40 transition-colors cursor-pointer inline-flex items-center gap-1.5"
                title="Analyze these logs with Deployat AI"
              >
                <Sparkles className="w-3.5 h-3.5" />
                <span>Diagnose with AI</span>
              </button>
            )}
            {displayedLogs.length > 0 && (
              <button
                onClick={handleCopyLogs}
                className="px-2.5 py-1 text-xs font-mono text-[#8b949e] hover:text-[#f0f6fc] rounded bg-[#0d1117] hover:bg-[#21262d] border border-[#30363d] transition-colors cursor-pointer inline-flex items-center gap-1.5"
                title="Copy all logs"
              >
                {copiedLogs ? (
                  <>
                    <Check className="w-3.5 h-3.5 text-[#3fb950]" />
                    <span className="text-[#3fb950]">Copied!</span>
                  </>
                ) : (
                  <>
                    <Copy className="w-3.5 h-3.5" />
                    <span>Copy</span>
                  </>
                )}
              </button>
            )}
          </div>
        </div>

        {/* Search & Filter Sub-bar */}
        <div className="bg-[#0d1117] border-b border-[#21262d] px-4 py-2 flex flex-wrap items-center justify-between gap-2 shrink-0">
          <div className="relative flex-1 min-w-[180px] max-w-xs">
            <Search className="w-3.5 h-3.5 text-[#6e7681] absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search logs..."
              className="w-full bg-[#161b22] border border-[#30363d] rounded-md pl-8 pr-7 py-1 text-xs font-mono text-[#c9d1d9] placeholder-[#6e7681] focus:outline-none focus:border-[#58a6ff]"
            />
            {searchQuery && (
              <button
                type="button"
                onClick={() => setSearchQuery('')}
                className="absolute right-2 top-1/2 -translate-y-1/2 text-[#6e7681] hover:text-[#f0f6fc] cursor-pointer"
                aria-label="Clear search"
              >
                <X className="w-3 h-3" />
              </button>
            )}
          </div>

          <div className="flex items-center gap-1.5 flex-wrap">
            {[
              { id: 'all', label: 'All' },
              { id: 'errors', label: `Errors${errorCount > 0 ? ` (${errorCount})` : ''}` },
              { id: 'build', label: 'Build' },
              { id: 'runtime', label: 'Runtime' }
            ].map((chip) => {
              const active = levelFilter === chip.id;
              const isErrorsChip = chip.id === 'errors' && errorCount > 0;
              return (
                <button
                  key={chip.id}
                  type="button"
                  onClick={() => setLevelFilter(chip.id)}
                  className={`px-2.5 py-1 rounded-md text-[11px] font-mono font-semibold border transition-colors cursor-pointer ${
                    active
                      ? isErrorsChip
                        ? 'bg-[#da3633]/20 text-[#f85149] border-[#da3633]/50'
                        : 'bg-[#21262d] text-[#f0f6fc] border-[#58a6ff]/50'
                      : 'bg-[#161b22] text-[#8b949e] hover:text-[#c9d1d9] border-[#30363d]'
                  }`}
                >
                  {chip.label}
                </button>
              );
            })}
          </div>
        </div>

        {/* Structured Column Log Rows */}
        <div 
          ref={logsContainerRef} 
          onScroll={handleLogsScroll} 
          className="flex-1 p-3 sm:p-4 overflow-y-auto font-mono text-xs sm:text-[13px] leading-relaxed select-text divide-y divide-[#161b22]"
        >
          {displayedLogs.length === 0 ? (
            <div className="flex items-center justify-center h-full text-[#8b949e] italic text-xs">
              No logs available for this session.
            </div>
          ) : filteredLogs.length === 0 ? (
            <div className="flex flex-col items-center justify-center h-full gap-2 text-[#8b949e] text-xs">
              <span>No log lines match your filter.</span>
              <button
                type="button"
                onClick={() => { setSearchQuery(''); setLevelFilter('all'); }}
                className="text-[#58a6ff] hover:underline cursor-pointer"
              >
                Reset filters
              </button>
            </div>
          ) : (
            filteredLogs.map((log, index) => {
              const { timestamp, tag, message } = parseLogLine(log.log_text);
              const text = log.log_text || '';
              const isError = isErrorLine(text);

              return (
                <div 
                  key={log.id || index}
                  className={`flex items-start gap-3 py-1 px-2 rounded hover:bg-[#161b22] transition-colors ${
                    isError ? 'bg-[#da3633]/10 text-[#f85149]' : ''
                  }`}
                >
                  {/* Timestamp Column */}
                  {timestamp && (
                    <span className="text-[#6e7681] text-[11px] shrink-0 font-mono pt-0.5 select-none w-16">
                      {timestamp}
                    </span>
                  )}

                  {/* Stage Tag Badge */}
                  {tag && (
                    <span className="text-[10px] font-bold uppercase tracking-wider shrink-0 px-1.5 py-0.2 rounded bg-[#21262d] text-[#58a6ff] border border-[#30363d] select-none">
                      {tag}
                    </span>
                  )}

                  {/* Log Content Message */}
                  <div className={`flex-1 break-all ${getLogColor(text)}`}>
                    {message || text}
                  </div>
                </div>
              );
            })
          )}
        </div>

      </div>

    </div>
  );
}
