import React, { useState } from 'react';
import { Play, RefreshCw, Copy, Check, Zap, Clock, ChevronDown, ChevronRight, AlertCircle } from 'lucide-react';

const METHOD_COLORS = {
  GET: 'bg-[#238636]/20 text-[#3fb950] border-[#238636]/40',
  POST: 'bg-[#1f6feb]/20 text-[#58a6ff] border-[#1f6feb]/40',
  PUT: 'bg-[#d29922]/20 text-[#d29922] border-[#d29922]/40',
  PATCH: 'bg-[#8957e5]/20 text-[#bc8cff] border-[#8957e5]/40',
  DELETE: 'bg-[#da3633]/20 text-[#f85149] border-[#da3633]/40',
};

export default function ApiTesterTab({ selectedProject, onTestEndpoint }) {
  const [method, setMethod] = useState('GET');
  const [path, setPath] = useState('/');
  const [headersText, setHeadersText] = useState('');
  const [bodyText, setBodyText] = useState('');
  const [showHeaders, setShowHeaders] = useState(false);
  const [isSending, setIsSending] = useState(false);
  const [response, setResponse] = useState(null);
  const [error, setError] = useState(null);
  const [copiedBody, setCopiedBody] = useState(false);

  if (!selectedProject) return null;

  const discoveredRoutes = Array.isArray(selectedProject.api_routes) ? selectedProject.api_routes : [];
  const canTest = selectedProject.status === 'RUNNING' || selectedProject.status === 'SLEEPING';

  const handleSelectRoute = (route) => {
    setMethod(route.method || 'GET');
    setPath(route.path || '/');
    setError(null);
  };

  const handleSend = async (e) => {
    e.preventDefault();
    setError(null);
    setResponse(null);

    let parsedHeaders = {};
    if (headersText.trim()) {
      try {
        parsedHeaders = JSON.parse(headersText);
        if (typeof parsedHeaders !== 'object' || Array.isArray(parsedHeaders) || parsedHeaders === null) {
          throw new Error('Headers must be a JSON object.');
        }
      } catch (err) {
        setError(`Invalid Headers JSON: ${err.message}`);
        return;
      }
    }

    setIsSending(true);
    try {
      const data = await onTestEndpoint(selectedProject.id, {
        method,
        path: path.trim() || '/',
        headers: parsedHeaders,
        body: method !== 'GET' && bodyText.trim() ? bodyText : null,
      });
      setResponse(data);
    } catch (err) {
      setError(err.response?.data?.detail || err.message || 'Failed to test endpoint.');
    } finally {
      setIsSending(false);
    }
  };

  const handleCopyBody = () => {
    if (!response?.body) return;
    navigator.clipboard.writeText(response.body);
    setCopiedBody(true);
    setTimeout(() => setCopiedBody(false), 2000);
  };

  const getStatusCodeStyle = (code) => {
    if (code >= 200 && code < 300) return 'bg-[#238636]/20 text-[#3fb950] border-[#238636]/40';
    if (code >= 300 && code < 400) return 'bg-[#1f6feb]/20 text-[#58a6ff] border-[#1f6feb]/40';
    if (code >= 400 && code < 500) return 'bg-[#d29922]/20 text-[#d29922] border-[#d29922]/40';
    return 'bg-[#da3633]/20 text-[#f85149] border-[#da3633]/40';
  };

  return (
    <div className="space-y-6 animate-fade-in max-w-5xl">
      <div>
        <h2 className="text-xl font-bold text-[#f0f6fc] tracking-tight flex items-center gap-2">
          <Zap className="w-5 h-5 text-[#3fb950]" />
          Built-in API Tester
        </h2>
        <p className="text-xs text-[#8b949e] mt-1">
          Test your backend endpoints directly from Deployat without CORS issues or Postman. Sleeping apps auto-wake automatically.
        </p>
      </div>

      {/* Discovered Routes Pills */}
      <div className="bg-[#161b22] border border-[#30363d] rounded-xl p-4 space-y-3">
        <div className="flex items-center justify-between">
          <span className="text-xs font-bold uppercase tracking-wider text-[#8b949e]">
            Auto-Discovered Routes ({discoveredRoutes.length})
          </span>
          {discoveredRoutes.length === 0 && (
            <span className="text-[11px] text-[#8b949e]">No routes detected automatically — type any path below.</span>
          )}
        </div>
        {discoveredRoutes.length > 0 && (
          <div className="flex flex-wrap gap-2 max-h-36 overflow-y-auto">
            {discoveredRoutes.map((route, idx) => (
              <button
                key={`${route.method}-${route.path}-${idx}`}
                type="button"
                onClick={() => handleSelectRoute(route)}
                className={`inline-flex items-center gap-2 px-2.5 py-1.5 rounded-md border text-xs font-mono transition-colors cursor-pointer ${
                  method === route.method && path === route.path
                    ? 'bg-[#21262d] border-[#58a6ff] text-[#f0f6fc]'
                    : 'bg-[#0d1117] border-[#30363d] text-[#c9d1d9] hover:border-[#8b949e]'
                }`}
                title={route.file ? `Defined in ${route.file}` : undefined}
              >
                <span className={`px-1.5 py-0.2 rounded text-[10px] font-bold border ${METHOD_COLORS[route.method] || 'bg-[#21262d] text-[#8b949e] border-[#30363d]'}`}>
                  {route.method}
                </span>
                <span>{route.path}</span>
              </button>
            ))}
          </div>
        )}
      </div>

      {/* Request Builder */}
      <form onSubmit={handleSend} className="bg-[#161b22] border border-[#30363d] rounded-xl p-5 space-y-4 shadow-sm">
        <div className="flex flex-col sm:flex-row gap-2.5">
          <select
            value={method}
            onChange={(e) => setMethod(e.target.value)}
            className="bg-[#0d1117] border border-[#30363d] text-[#f0f6fc] font-mono text-xs sm:text-sm font-bold rounded-md px-3 py-2.5 focus:outline-none focus:border-[#58a6ff]"
          >
            {['GET', 'POST', 'PUT', 'PATCH', 'DELETE'].map((m) => (
              <option key={m} value={m}>{m}</option>
            ))}
          </select>

          <input
            type="text"
            value={path}
            onChange={(e) => setPath(e.target.value)}
            placeholder="/api/health"
            className="input-field flex-1 font-mono text-xs sm:text-sm py-2.5"
          />

          <button
            type="submit"
            disabled={isSending || !canTest}
            className="btn btn-primary text-xs sm:text-sm font-semibold px-5 py-2.5 flex items-center justify-center gap-2 shrink-0"
          >
            {isSending ? (
              <><RefreshCw className="w-4 h-4 animate-spin" /> Sending...</>
            ) : (
              <><Play className="w-4 h-4 fill-current" /> Send</>
            )}
          </button>
        </div>

        {!canTest && (
          <div className="text-xs text-[#d29922] flex items-center gap-2 bg-[#d29922]/10 border border-[#d29922]/30 rounded-md px-3 py-2">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>App is currently <strong>{selectedProject.status}</strong>. Wait until it is RUNNING (or SLEEPING) to test endpoints.</span>
          </div>
        )}

        {(/\/:[A-Za-z0-9_]+|\/\{[^}]+\}/.test(path)) && (
          <div className="text-xs text-[#58a6ff] flex items-center gap-2 bg-[#1f6feb]/10 border border-[#1f6feb]/30 rounded-md px-3 py-2">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>This route has a placeholder parameter (like <code className="bg-[#0d1117] px-1 rounded">:id</code>). Replace it with a real ID in the URL bar before clicking Send.</span>
          </div>
        )}

        {/* Optional Headers */}
        <div>
          <button
            type="button"
            onClick={() => setShowHeaders(!showHeaders)}
            className="text-xs text-[#8b949e] hover:text-[#f0f6fc] font-mono flex items-center gap-1 cursor-pointer"
          >
            {showHeaders ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronRight className="w-3.5 h-3.5" />}
            <span>Custom Headers (JSON)</span>
          </button>
          {showHeaders && (
            <textarea
              value={headersText}
              onChange={(e) => setHeadersText(e.target.value)}
              placeholder={'{\n  "Authorization": "Bearer your-token"\n}'}
              className="mt-2 w-full h-24 bg-[#0d1117] border border-[#30363d] rounded-lg p-3 text-xs font-mono text-[#c9d1d9] placeholder-[#484f58] focus:border-[#58a6ff] focus:outline-none resize-y"
            />
          )}
        </div>

        {/* Request Body (for POST/PUT/PATCH/DELETE) */}
        {method !== 'GET' && (
          <div className="space-y-1.5">
            <label className="text-xs font-semibold text-[#8b949e]">Request Body (JSON)</label>
            <textarea
              value={bodyText}
              onChange={(e) => setBodyText(e.target.value)}
              placeholder={'{\n  "key": "value"\n}'}
              className="w-full h-28 bg-[#0d1117] border border-[#30363d] rounded-lg p-3 text-xs font-mono text-[#c9d1d9] placeholder-[#484f58] focus:border-[#58a6ff] focus:outline-none resize-y"
            />
          </div>
        )}
      </form>

      {/* Error Message */}
      {error && (
        <div className="bg-[#da3633]/10 border border-[#da3633]/40 rounded-xl p-4 text-xs text-[#f85149] flex items-start gap-2.5">
          <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
          <span>{error}</span>
        </div>
      )}

      {/* Response Panel */}
      {response && (
        <div className="bg-[#0d1117] border border-[#30363d] rounded-xl overflow-hidden shadow-sm">
          <div className="bg-[#161b22] border-b border-[#30363d] px-4 py-2.5 flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-3 text-xs font-mono">
              <span className={`px-2.5 py-0.5 rounded-full font-bold border ${getStatusCodeStyle(response.status_code)}`}>
                {response.status_code} {response.reason}
              </span>
              <span className="text-[#8b949e] inline-flex items-center gap-1">
                <Clock className="w-3.5 h-3.5" /> {response.elapsed_ms} ms
              </span>
              {response.woke_from_sleep && (
                <span className="text-[11px] px-2 py-0.5 rounded bg-[#8957e5]/20 text-[#bc8cff] border border-[#8957e5]/40">
                  Auto-woken from sleep
                </span>
              )}
            </div>

            {response.body && (
              <button
                type="button"
                onClick={handleCopyBody}
                className="px-2.5 py-1 text-xs font-mono text-[#8b949e] hover:text-[#f0f6fc] rounded bg-[#0d1117] border border-[#30363d] inline-flex items-center gap-1.5 cursor-pointer"
              >
                {copiedBody ? <><Check className="w-3.5 h-3.5 text-[#3fb950]" /> Copied</> : <><Copy className="w-3.5 h-3.5" /> Copy</>}
              </button>
            )}
          </div>

          <pre className="p-4 text-xs font-mono text-[#c9d1d9] overflow-x-auto max-h-96 leading-relaxed">
            {response.body || '(empty response body)'}
          </pre>
        </div>
      )}
    </div>
  );
}
