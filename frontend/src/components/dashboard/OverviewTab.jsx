import React, { useState } from 'react';
import { 
  Globe, GitBranch, RotateCcw, RefreshCw, Copy, Check, Cpu, Clock, ShieldAlert, History, AlertTriangle, Sparkles
} from 'lucide-react';
import GithubIcon from '../common/GithubIcon';
import { getProjectTypeBadge } from '../../utils/helpers';

export default function OverviewTab({
  selectedProject,
  getProjectDisplayName,
  getAppUrl,
  getStatusBadge,
  handleRestart,
  handleRollback,
  handleManualDeploy,
  onDiagnoseWithAi,
  aiEnabled,
  user,
  resourceStats
}) {
  const [copiedUrl, setCopiedUrl] = useState(false);

  if (!selectedProject) return null;

  const handleCopyUrl = (e) => {
    e.preventDefault();
    e.stopPropagation();
    const url = getAppUrl(selectedProject);
    navigator.clipboard.writeText(url);
    setCopiedUrl(true);
    setTimeout(() => setCopiedUrl(false), 2000);
  };

  const isRunning = selectedProject.status === 'RUNNING';
  const isSleeping = selectedProject.status === 'SLEEPING';
  const isBuilding = selectedProject.status === 'BUILDING';

  const avatarUrl = user?.user_metadata?.avatar_url;
  const username = user?.user_metadata?.user_name || user?.email?.split('@')[0] || 'Developer';
  const initial = (username[0] || 'D').toUpperCase();

  return (
    <div className="space-y-6 animate-fade-in max-w-6xl">
      
      {/* 1. PROJECT HERO CARD */}
      <div className="bg-[#161b22] border border-[#30363d] rounded-xl p-6 sm:p-7 shadow-sm">
        <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-6">
          
          {/* Left Side: Project Details */}
          <div className="space-y-3 min-w-0">
            <div className="flex items-center gap-3 flex-wrap">
              <h2 className="text-2xl sm:text-3xl font-bold text-[#f0f6fc] tracking-tight">
                {getProjectDisplayName(selectedProject)}
              </h2>
              <span className={`text-[11px] font-mono uppercase font-semibold px-2.5 py-0.5 rounded border ${getProjectTypeBadge(selectedProject.project_type)}`}>
                {selectedProject.project_type || 'backend'}
              </span>
            </div>

            {/* Direct URL & Copy Button */}
            <div className="flex items-center gap-2 text-sm font-mono pt-0.5 min-w-0">
              {selectedProject.port ? (
                <div className="flex items-center gap-2 min-w-0 max-w-full">
                  <Globe className="w-4 h-4 text-[#58a6ff] shrink-0" />
                  <a
                    href={getAppUrl(selectedProject)}
                    target="_blank"
                    rel="noreferrer"
                    className="text-[#58a6ff] hover:text-[#79c0ff] hover:underline font-semibold truncate"
                    title={getAppUrl(selectedProject)}
                  >
                    {getAppUrl(selectedProject)}
                  </a>
                  <button
                    onClick={handleCopyUrl}
                    className="p-1 px-1.5 text-[#8b949e] hover:text-[#f0f6fc] rounded hover:bg-[#21262d] transition-colors cursor-pointer inline-flex items-center gap-1 bg-[#0d1117] border border-[#30363d] shrink-0"
                    title="Copy URL"
                  >
                    {copiedUrl ? (
                      <>
                        <Check className="w-3.5 h-3.5 text-[#3fb950]" />
                        <span className="text-[11px] text-[#3fb950] font-sans">Copied!</span>
                      </>
                    ) : (
                      <>
                        <Copy className="w-3.5 h-3.5" />
                        <span className="text-[11px] text-[#8b949e] font-sans hover:text-[#f0f6fc]">Copy</span>
                      </>
                    )}
                  </button>
                </div>
              ) : (
                <span className="text-xs text-[#8b949e] italic">No active port assigned</span>
              )}
            </div>

            {/* Clean Spec Badges (Without dots, with 512 MB & clean badges) */}
            <div className="flex flex-wrap items-center gap-2.5 text-xs font-mono text-[#8b949e]">
              <span className="inline-flex items-center gap-1.5 text-[#c9d1d9] font-medium bg-[#0d1117] px-2.5 py-1 rounded-md border border-[#30363d]">
                <GitBranch className="w-3.5 h-3.5 text-[#2ea043]" />
                {selectedProject.branch || 'main'}
              </span>
              <a
                href={selectedProject.github_url}
                target="_blank"
                rel="noreferrer"
                className="text-[#8b949e] hover:text-[#58a6ff] truncate max-w-xs inline-flex items-center gap-1.5 bg-[#0d1117] px-2.5 py-1 rounded-md border border-[#30363d] transition-colors"
                title="View repository on GitHub"
              >
                <GithubIcon className="w-3.5 h-3.5 text-[#c9d1d9]" />
                <span>{selectedProject.github_url.replace('https://github.com/', '')}</span>
              </a>
              <span className="inline-flex items-center gap-1.5 text-[#8b949e] bg-[#0d1117] px-2.5 py-1 rounded-md border border-[#30363d]">
                <Cpu className="w-3.5 h-3.5 text-[#58a6ff]" />
                {(selectedProject?.project_type === 'frontend' ? resourceStats?.mem_limit_frontend_mb : resourceStats?.mem_limit_backend_mb) || 512} MB RAM
              </span>
              <span className="inline-flex items-center gap-1.5 text-[#8b949e] bg-[#0d1117] px-2.5 py-1 rounded-md border border-[#30363d]">
                <Clock className="w-3.5 h-3.5 text-[#bc8cff]" />
                {selectedProject?.project_type === 'frontend' ? 'Always On' : 'Auto-Sleep 5m'}
              </span>
            </div>
          </div>

          {/* Right Side: Action Buttons */}
          <div className="flex flex-wrap items-center gap-2.5 shrink-0 pt-2 lg:pt-0">
            {isRunning && (
              <button
                onClick={() => handleRestart(selectedProject.id)}
                className="btn btn-outline text-xs font-semibold px-3.5 py-2 flex items-center gap-1.5 shadow-sm"
                title="Restart container (~2s)"
              >
                <RotateCcw className="w-3.5 h-3.5 text-[#8b949e]" />
                Restart
              </button>
            )}

            {selectedProject.has_previous_version && !isBuilding && (
              <button
                onClick={() => handleRollback(selectedProject.id)}
                className="btn btn-outline text-xs font-semibold px-3.5 py-2 flex items-center gap-1.5 shadow-sm border-[#d29922]/40 text-[#d29922] hover:text-[#f0f6fc]"
                title="Roll back to previous working image (~2s)"
              >
                <History className="w-3.5 h-3.5" />
                Rollback
              </button>
            )}

            <button
              onClick={() => handleManualDeploy(selectedProject.id)}
              disabled={isBuilding}
              className="btn btn-outline text-xs font-semibold px-3.5 py-2 flex items-center gap-1.5 shadow-sm"
              title="Full Rebuild and Redeploy"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${isBuilding ? 'animate-spin' : ''}`} />
              Redeploy
            </button>

            {isRunning && selectedProject.port ? (
              <a
                href={getAppUrl(selectedProject)}
                target="_blank"
                rel="noreferrer"
                className="btn btn-primary text-xs font-semibold px-4 py-2 flex items-center gap-1.5 shadow-sm"
              >
                <Globe className="w-3.5 h-3.5" />
                <span>Visit Application</span>
              </a>
            ) : isSleeping && selectedProject.port ? (
              <a
                href={getAppUrl(selectedProject)}
                target="_blank"
                rel="noreferrer"
                className="px-4 py-2 bg-[#8957e5] hover:bg-[#7a49db] text-white text-xs font-semibold rounded-md transition-colors flex items-center gap-1.5 shadow-sm"
              >
                <span>Wake & Visit App</span>
              </a>
            ) : null}
          </div>

        </div>
      </div>

      {/* 2. DEPLOYMENT METADATA / RAM CARD (Clean 4-Column Summary) */}
      <div className="bg-[#161b22] border border-[#30363d] rounded-xl p-5 sm:p-6 shadow-sm">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-6">
          
          {/* Item 1: Memory & Tier */}
          <div className="space-y-1.5">
            <div className="text-xs font-medium text-[#8b949e]">
              Memory & Tier
            </div>
            {(() => {
              const containerName = `deploy-${selectedProject.id.substring(0, 8)}`;
              const stats = resourceStats?.data?.find(s => s.container_name === containerName);
              const memLimit = (selectedProject?.project_type === 'frontend' ? resourceStats?.mem_limit_frontend_mb : resourceStats?.mem_limit_backend_mb) || 512;
              const memUsage = stats?.mem_usage_mb || 0;
              const memPercent = memLimit > 0 ? Math.min(100, Math.round((memUsage / memLimit) * 100)) : 0;
              const cpuPercent = stats?.cpu_percent ?? 0;
              const imageSizeMb = stats?.image_size_mb || 0;
              return (
                <div className="space-y-1.5">
                  <div className="font-mono text-sm font-semibold text-[#f0f6fc] flex items-center gap-1.5">
                    <span>{memLimit} MB</span>
                    <span className="text-[11px] text-[#8b949e] font-sans font-normal">(Free Tier)</span>
                  </div>
                  {selectedProject.status === 'RUNNING' && (
                    <div className="space-y-1">
                      <div className="w-full h-1.5 bg-[#21262d] rounded-full overflow-hidden">
                        <div 
                          className={`h-full rounded-full transition-all duration-500 ${
                            memPercent > 85 ? 'bg-[#f85149]' : memPercent > 60 ? 'bg-[#d29922]' : 'bg-[#3fb950]'
                          }`}
                          style={{ width: `${memPercent}%` }}
                        />
                      </div>
                      <div className="text-[10px] text-[#8b949e] font-mono">
                        {memUsage} / {memLimit} MB ({memPercent}%)
                      </div>
                    </div>
                  )}
                  {(isRunning || imageSizeMb > 0) && (
                    <div className="flex flex-wrap items-center gap-2 pt-0.5 text-[10px] font-mono text-[#8b949e]">
                      {isRunning && (
                        <span className="px-1.5 py-0.5 rounded bg-[#0d1117] border border-[#30363d] text-[#c9d1d9]">
                          CPU: {cpuPercent}%
                        </span>
                      )}
                      {imageSizeMb > 0 && (
                        <span className="px-1.5 py-0.5 rounded bg-[#0d1117] border border-[#30363d] text-[#c9d1d9]">
                          Image: {imageSizeMb} MB
                        </span>
                      )}
                    </div>
                  )}
                </div>
              );
            })()}
          </div>

          {/* Item 2: Status */}
          <div className="space-y-1.5">
            <div className="text-xs font-medium text-[#8b949e]">
              Status
            </div>
            <div className="flex items-center gap-2">
              <span className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-mono font-semibold border ${getStatusBadge(selectedProject.status)}`}>
                {selectedProject.status}
              </span>
            </div>
          </div>

          {/* Item 3: Port Mapping */}
          <div className="space-y-1.5">
            <div className="text-xs font-medium text-[#8b949e]">
              Port Mapping
            </div>
            <div className="font-mono text-sm font-semibold text-[#58a6ff]">
              {selectedProject.port ? `:${selectedProject.port}` : 'Unassigned'}
            </div>
          </div>

          {/* Item 4: Triggered By */}
          <div className="space-y-1.5">
            <div className="text-xs font-medium text-[#8b949e]">
              Triggered By
            </div>
            <div className="flex items-center gap-2 text-sm font-medium text-[#f0f6fc]">
              {avatarUrl ? (
                <img src={avatarUrl} alt={username} className="w-5 h-5 rounded-full border border-[#30363d]" />
              ) : (
                <div className="w-5 h-5 rounded-full bg-[#238636]/20 border border-[#238636]/40 flex items-center justify-center text-[10px] text-[#3fb950] font-bold">
                  {initial}
                </div>
              )}
              <span className="truncate">{username}</span>
            </div>
          </div>

        </div>
      </div>

      {/* 3. ROLLBACK / KEPT PREVIOUS VERSION / FAILED BANNER */}
      {(selectedProject.status === 'FAILED' || selectedProject.last_deploy_status === 'ROLLED_BACK' || selectedProject.last_deploy_status === 'FAILED_KEPT_PREVIOUS' || selectedProject.last_deploy_status === 'MANUAL_ROLLED_BACK') && (
        <div className={`rounded-xl p-4 flex flex-wrap items-start justify-between gap-3 shadow-sm border ${
          selectedProject.last_deploy_status === 'MANUAL_ROLLED_BACK'
            ? 'bg-[#1f6feb]/10 border-[#1f6feb]/40'
            : 'bg-[#d29922]/10 border-[#d29922]/40'
        }`}>
          <div className="flex items-start gap-3 flex-1 min-w-0">
            {selectedProject.last_deploy_status === 'MANUAL_ROLLED_BACK' ? (
              <History className="w-5 h-5 text-[#58a6ff] shrink-0 mt-0.5" />
            ) : (
              <AlertTriangle className="w-5 h-5 text-[#d29922] shrink-0 mt-0.5" />
            )}
            <div className="space-y-1 flex-1 min-w-0">
              <div className={`text-xs font-bold ${
                selectedProject.last_deploy_status === 'MANUAL_ROLLED_BACK' ? 'text-[#58a6ff]' : 'text-[#d29922]'
              }`}>
                {selectedProject.last_deploy_status === 'MANUAL_ROLLED_BACK'
                  ? 'Manually rolled back to your previous working version.'
                  : selectedProject.last_deploy_status === 'FAILED_KEPT_PREVIOUS'
                  ? 'Latest deploy failed to build — your previous working version stayed live!'
                  : selectedProject.last_deploy_status === 'ROLLED_BACK'
                  ? 'Latest deploy crashed on startup — automatically rolled back to your previous working version!'
                  : 'Latest deployment failed.'}
              </div>
              {selectedProject.last_deploy_error && (
                <p className="text-[11px] font-mono text-[#c9d1d9] bg-[#0d1117] border border-[#30363d] rounded px-2.5 py-1.5 truncate">
                  {selectedProject.last_deploy_error}
                </p>
              )}
            </div>
          </div>
          {aiEnabled && selectedProject.last_deploy_status !== 'MANUAL_ROLLED_BACK' && (
            <button
              type="button"
              onClick={() => onDiagnoseWithAi?.('Why did this deploy fail and how do I fix it?')}
              className="px-3 py-1.5 text-xs font-semibold rounded-md bg-[#8957e5]/20 hover:bg-[#8957e5]/35 text-[#bc8cff] hover:text-[#f0f6fc] border border-[#8957e5]/40 inline-flex items-center gap-1.5 cursor-pointer shrink-0"
            >
              <Sparkles className="w-3.5 h-3.5" /> Diagnose with AI
            </button>
          )}
        </div>
      )}

      {/* 4. BACKEND URL TIP (shown below latest deploy section for backend projects) */}
      {selectedProject.project_type === 'backend' && selectedProject.port && (
        <div className="flex items-start gap-2.5 p-4 rounded-xl bg-[#1f6feb]/10 border border-[#1f6feb]/30 shadow-sm">
          <span className="text-base leading-none mt-0.5">💡</span>
          <p className="text-xs text-[#58a6ff] leading-relaxed">
            <span className="font-semibold">Deploying a frontend too?</span> Copy this URL and add it as{' '}
            <code className="bg-[#0d1117] px-1.5 py-0.5 rounded text-[#bc8cff] border border-[#30363d]">VITE_API_URL</code>{' '}
            in your frontend's environment variables.
          </p>
        </div>
      )}

      {/* 5. SECURITY WARNINGS BANNER (from Repo Secret Scanner) */}
      {Array.isArray(selectedProject.security_warnings) && selectedProject.security_warnings.length > 0 && (
        <div className="bg-[#da3633]/10 border border-[#da3633]/40 rounded-xl p-5 space-y-3 shadow-sm">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="flex items-start gap-3 flex-1 min-w-0">
              <ShieldAlert className="w-5 h-5 text-[#f85149] shrink-0 mt-0.5" />
              <div className="space-y-1 flex-1">
                <h3 className="text-sm font-bold text-[#f85149]">
                  Security Alert: {selectedProject.security_warnings.length} exposed secret / .env warning(s) found in repo
                </h3>
                <p className="text-xs text-[#c9d1d9] leading-relaxed">
                  Public GitHub repositories expose committed <code className="bg-[#0d1117] px-1 py-0.5 rounded text-[#bc8cff]">.env</code> files and API keys to anyone. Remove them from GitHub, rotate those keys, and move them to the <strong>Environment Variables</strong> tab.
                </p>
              </div>
            </div>
            {aiEnabled && (
              <button
                type="button"
                onClick={() => onDiagnoseWithAi?.('How do I remove the exposed .env file or API keys from GitHub and move them to Deployat Environment Variables?')}
                className="px-3 py-1.5 text-xs font-semibold rounded-md bg-[#8957e5]/20 hover:bg-[#8957e5]/35 text-[#bc8cff] hover:text-[#f0f6fc] border border-[#8957e5]/40 inline-flex items-center gap-1.5 cursor-pointer shrink-0"
              >
                <Sparkles className="w-3.5 h-3.5" /> Fix with AI
              </button>
            )}
          </div>
          <div className="max-h-40 overflow-y-auto space-y-1.5">
            {selectedProject.security_warnings.map((w, idx) => (
              <div key={idx} className="bg-[#0d1117] border border-[#30363d] rounded-lg px-3 py-2 text-xs font-mono flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <span className={`inline-block uppercase text-[10px] font-bold px-1.5 py-0.5 rounded mr-2 ${
                    w.severity === 'critical' ? 'bg-[#da3633]/25 text-[#f85149]' : 'bg-[#d29922]/25 text-[#d29922]'
                  }`}>
                    {w.severity || 'warning'}
                  </span>
                  <span className="text-[#f0f6fc] break-all">{w.file}:{w.line}</span>
                  <div className="text-[#8b949e] text-[11px] font-sans mt-0.5">{w.message}</div>
                </div>
                {w.preview && <span className="text-[#bc8cff] shrink-0">{w.preview}</span>}
              </div>
            ))}
          </div>
        </div>
      )}

    </div>
  );
}
