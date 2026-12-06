import React, { useState, useEffect } from 'react';
import { Settings, GitBranch, Folder, Play, RefreshCw, Save, Trash2, Webhook, Copy, Check } from 'lucide-react';
import { getProjectDisplayName } from '../../utils/helpers';
import { BACKEND_URL } from '../../utils/constants';

export default function SettingsTab({
  selectedProject,
  handleSaveSettings,
  isSavingSettings,
  setDeleteConfirmProject
}) {
  const [localName, setLocalName] = useState(() => getProjectDisplayName(selectedProject));
  const [localBranch, setLocalBranch] = useState(selectedProject?.branch || 'main');
  const [localRootDir, setLocalRootDir] = useState(selectedProject?.root_directory || '/');
  const [localStartCmd, setLocalStartCmd] = useState(selectedProject?.start_command || '');
  const [copiedWebhook, setCopiedWebhook] = useState(false);

  const projectId = selectedProject?.id;
  const projectNameVal = selectedProject?.name;
  const projectGithubUrl = selectedProject?.github_url;
  const projectBranch = selectedProject?.branch;
  const projectRootDir = selectedProject?.root_directory;
  const projectStartCmd = selectedProject?.start_command;

  // Re-sync when switching projects or when saved project fields change
  useEffect(() => {
    if (!projectId) return;
    const derivedName = projectNameVal || projectGithubUrl?.split('/').pop()?.replace('.git', '') || 'Project';
    setLocalName(derivedName);
    setLocalBranch(projectBranch || 'main');
    setLocalRootDir(projectRootDir || '/');
    setLocalStartCmd(projectStartCmd || '');
  }, [projectId, projectNameVal, projectGithubUrl, projectBranch, projectRootDir, projectStartCmd]);

  if (!selectedProject) return null;

  const isLocalHost =
    window.location.hostname === 'localhost' || window.location.hostname === '127.0.0.1';
  const webhookUrl = isLocalHost
    ? `${BACKEND_URL.replace(/\/$/, '')}/webhook/`
    : `${window.location.origin}/webhook/`;

  const handleCopyWebhook = () => {
    navigator.clipboard.writeText(webhookUrl);
    setCopiedWebhook(true);
    setTimeout(() => setCopiedWebhook(false), 2000);
  };

  const onSubmit = (e) => {
    e.preventDefault();
    handleSaveSettings({
      name: localName,
      branch: localBranch,
      root_directory: localRootDir,
      start_command: localStartCmd
    });
  };

  return (
    <div className="space-y-8 animate-fade-in max-w-4xl">
      <div>
        <h2 className="text-xl font-bold text-[#f0f6fc] tracking-tight flex items-center gap-2">
          <Settings className="w-5 h-5 text-[#d29922]" />
          Project Settings
        </h2>
        <p className="text-xs text-[#8b949e] mt-1">Configure root directories, startup commands, or permanently remove deployment.</p>
      </div>

      {/* Build Settings & Project Identity */}
      <form onSubmit={onSubmit} className="bg-[#161b22] border border-[#30363d] rounded-xl p-6 space-y-6 shadow-sm">
        <div className="space-y-2">
          <label className="text-sm font-semibold text-[#f0f6fc] flex items-center gap-2">
            <GitBranch className="w-4 h-4 text-[#58a6ff]" /> Project Name
          </label>
          <p className="text-xs text-[#8b949e]">Change the displayed name of this project across the dashboard, logs, and database.</p>
          <input 
            type="text" 
            value={localName}
            onChange={(e) => setLocalName(e.target.value)}
            placeholder="e.g. My Custom App"
            className="input-field max-w-md font-mono text-sm py-2 px-3.5"
          />
        </div>

        <div className="space-y-2 pt-4 border-t border-[#30363d]">
          <label className="text-sm font-semibold text-[#f0f6fc] flex items-center gap-2">
            <GitBranch className="w-4 h-4 text-[#3fb950]" /> Git Branch
          </label>
          <p className="text-xs text-[#8b949e]">Branch built during manual redeploys and matched on automatic GitHub webhook pushes.</p>
          <input 
            type="text" 
            value={localBranch}
            onChange={(e) => setLocalBranch(e.target.value)}
            placeholder="main"
            className="input-field max-w-md font-mono text-sm py-2 px-3.5"
          />
        </div>

        <div className="space-y-2 pt-4 border-t border-[#30363d]">
          <label className="text-sm font-semibold text-[#f0f6fc] flex items-center gap-2">
            <Folder className="w-4 h-4 text-[#d29922]" /> Root Directory
          </label>
          <p className="text-xs text-[#8b949e]">Specify the folder inside your repo where code resides (useful for monorepos, e.g. <code className="bg-[#0d1117] text-[#58a6ff] px-1 py-0.5 rounded text-xs font-mono">/server</code> or <code className="bg-[#0d1117] text-[#58a6ff] px-1 py-0.5 rounded text-xs font-mono">/backend</code>).</p>
          <input 
            type="text" 
            value={localRootDir}
            onChange={(e) => setLocalRootDir(e.target.value)}
            placeholder="/server"
            className="input-field max-w-md font-mono text-sm py-2 px-3.5"
          />
        </div>
        
        <div className="space-y-2 pt-4 border-t border-[#30363d]">
          <label className="text-sm font-semibold text-[#f0f6fc] flex items-center gap-2">
            <Play className="w-4 h-4 text-[#3fb950]" /> Start Command Override
          </label>
          <p className="text-xs text-[#8b949e]">Override default startup command. Leave empty for auto-detection (e.g. <code className="bg-[#0d1117] text-[#3fb950] px-1 py-0.5 rounded text-xs font-mono">npm start</code> or <code className="bg-[#0d1117] text-[#3fb950] px-1 py-0.5 rounded text-xs font-mono">node index.js</code>).</p>
          <input 
            type="text" 
            value={localStartCmd}
            onChange={(e) => setLocalStartCmd(e.target.value)}
            placeholder="e.g. node index.js"
            className="input-field max-w-md font-mono text-sm py-2 px-3.5"
          />
        </div>

        <div className="pt-2 flex flex-wrap items-center gap-3">
          <button type="submit" disabled={isSavingSettings} className="btn btn-primary text-xs font-semibold px-5 py-2.5">
            {isSavingSettings ? (
              <><RefreshCw className="w-4 h-4 animate-spin" /> Saving...</>
            ) : (
              <><Save className="w-4 h-4" /> Save Settings</>
            )}
          </button>
          <span className="text-xs text-[#8b949e]">
            Branch, Root Dir, and Start Command changes apply on your next Redeploy.
          </span>
        </div>
      </form>

      {/* Auto-Deploy GitHub Webhook Info */}
      <div className="bg-[#161b22] border border-[#30363d] rounded-xl p-6 space-y-4 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Webhook className="w-4.5 h-4.5 text-[#58a6ff]" />
            <h3 className="text-sm font-bold text-[#f0f6fc]">Auto-Deploy on Git Push (GitHub Webhook)</h3>
          </div>
          <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-[#0d1117] text-[#3fb950] border border-[#30363d]">
            Tracking: {selectedProject.branch || 'main'}
          </span>
        </div>
        <p className="text-xs text-[#8b949e] leading-relaxed">
          Automatically rebuild and redeploy whenever you push commits to branch{' '}
          <code className="bg-[#0d1117] text-[#f0f6fc] px-1.5 py-0.5 rounded font-mono">{selectedProject.branch || 'main'}</code>.
        </p>

        <div className="flex items-center gap-2">
          <code className="flex-1 bg-[#0d1117] border border-[#30363d] rounded-lg px-3 py-2 text-xs font-mono text-[#58a6ff] truncate">
            {webhookUrl}
          </code>
          <button
            type="button"
            onClick={handleCopyWebhook}
            className="btn btn-outline text-xs px-3 py-2 flex items-center gap-1.5 shrink-0"
          >
            {copiedWebhook ? (
              <><Check className="w-3.5 h-3.5 text-[#3fb950]" /> Copied</>
            ) : (
              <><Copy className="w-3.5 h-3.5" /> Copy URL</>
            )}
          </button>
        </div>

        <ol className="text-xs text-[#8b949e] space-y-1 list-decimal list-inside">
          <li>Open your GitHub repository → <strong className="text-[#c9d1d9]">Settings → Webhooks → Add webhook</strong>.</li>
          <li>Paste the Payload URL above, set Content type to <code className="bg-[#0d1117] text-[#c9d1d9] px-1 rounded">application/json</code>, and enter your server&apos;s <code className="bg-[#0d1117] text-[#bc8cff] px-1 rounded">GITHUB_WEBHOOK_SECRET</code>.</li>
          <li>Select <strong className="text-[#c9d1d9]">Just the push event</strong> and save.</li>
        </ol>
      </div>

      {/* Danger Zone */}
      <div className="space-y-3">
        <h3 className="text-base font-bold text-[#f85149]">Danger Zone</h3>
        <div className="bg-[#da3633]/10 border border-[#da3633]/30 rounded-xl p-6 flex flex-wrap items-center justify-between gap-4">
          <div>
            <h4 className="font-bold text-sm text-[#f0f6fc]">Delete this project</h4>
            <p className="text-xs text-[#8b949e] mt-1">Stops Docker container, frees allocated port, and drops records from database.</p>
          </div>
          <button 
            onClick={() => setDeleteConfirmProject(selectedProject)} 
            className="btn btn-danger text-xs font-semibold px-4 py-2"
          >
            <Trash2 className="w-4 h-4" /> Delete App
          </button>
        </div>
      </div>
    </div>
  );
}
