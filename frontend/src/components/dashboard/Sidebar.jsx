import React from 'react';
import { Layers, LayoutDashboard, Terminal, Database, Settings, LogOut, Info, Zap, X } from 'lucide-react';
import DeployatLogo from '../common/DeployatLogo';
import GithubIcon from '../common/GithubIcon';
import { getProjectTypeBadge } from '../../utils/helpers';

export default function Sidebar({
  activeTab,
  setActiveTab,
  selectedProject,
  projects,
  handleSelectProject,
  user,
  handleLogout,
  avatarUrl,
  getProjectDisplayName,
  mobileOpen = false,
  onCloseMobile
}) {
  const navigateTab = (tab) => {
    setActiveTab(tab);
    onCloseMobile?.();
  };

  return (
    <>
      {mobileOpen && (
        <div
          className="fixed inset-0 z-30 bg-[#010409]/70 backdrop-blur-[1px] md:hidden"
          onClick={() => onCloseMobile?.()}
        />
      )}
      <aside
        className={`fixed inset-y-0 left-0 z-40 w-64 bg-[#0d1117] border-r border-[#30363d] flex flex-col justify-between shrink-0 h-screen select-none transform transition-transform duration-200 md:sticky md:top-0 md:translate-x-0 ${
          mobileOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
      <div className="flex flex-col overflow-y-auto">
        {/* Platform Branding */}
        <div className="px-5 py-4 border-b border-[#30363d] flex items-center justify-between">
          <DeployatLogo />
          {onCloseMobile && (
            <button
              type="button"
              onClick={onCloseMobile}
              className="md:hidden p-1.5 text-[#8b949e] hover:text-[#f0f6fc] rounded hover:bg-[#21262d]"
              aria-label="Close sidebar"
            >
              <X className="w-4 h-4" />
            </button>
          )}
        </div>

        {/* 1. PROJECTS BUTTON */}
        <div className="p-3 pb-2 border-b border-[#30363d]">
          <button
            onClick={() => navigateTab('projects')}
            className={`w-full flex items-center gap-3 px-3.5 py-2.5 rounded-lg text-sm transition-all cursor-pointer ${
              activeTab === 'projects'
                ? 'bg-[#21262d] text-[#f0f6fc] border border-[#30363d] shadow-sm font-semibold'
                : 'text-[#8b949e] hover:text-[#f0f6fc] hover:bg-[#161b22] border border-transparent font-medium'
            }`}
          >
            <Layers className="w-4.5 h-4.5 text-[#58a6ff]" />
            <span>Projects</span>
          </button>
        </div>

        {/* 2. PROJECT SELECTOR PILLS + MANAGEMENT NAVIGATION */}
        <nav className="p-3 space-y-1">
          <div className="px-2 py-1 text-[10px] font-bold uppercase tracking-wider text-[#8b949e]">
            {projects.length > 0 ? 'Your Services' : 'Project'}
          </div>

          {projects.length > 0 && (
            <div className="space-y-1.5 pb-2.5 mb-2 border-b border-[#30363d]/70">
              {projects.map((p) => {
                const isSelected = selectedProject?.id === p.id;
                const dotColor =
                  p.status === 'RUNNING' ? 'bg-[#3fb950]' :
                  p.status === 'FAILED' ? 'bg-[#f85149]' :
                  p.status === 'BUILDING' ? 'bg-[#58a6ff] animate-pulse' :
                  p.status === 'SLEEPING' ? 'bg-[#bc8cff]' : 'bg-[#d29922]';
                return (
                  <button
                    key={p.id}
                    type="button"
                    onClick={() => {
                      handleSelectProject(p.id);
                      if (activeTab === 'projects' || activeTab === 'platform-info') {
                        setActiveTab('overview');
                      }
                      onCloseMobile?.();
                    }}
                    className={`w-full flex items-center justify-between gap-2 px-2.5 py-2 rounded-lg text-xs transition-all cursor-pointer border ${
                      isSelected
                        ? 'bg-[#21262d] border-[#58a6ff]/60 text-[#f0f6fc] shadow-sm'
                        : 'bg-[#161b22]/50 border-[#30363d]/70 text-[#8b949e] hover:text-[#f0f6fc] hover:border-[#8b949e]/60'
                    }`}
                  >
                    <div className="flex items-center gap-2 min-w-0">
                      <span className={`w-2 h-2 rounded-full shrink-0 ${dotColor}`} />
                      <span className="font-semibold truncate">{getProjectDisplayName(p)}</span>
                    </div>
                    <span className={`text-[9px] font-mono uppercase font-bold px-1.5 py-0.2 rounded border shrink-0 ${getProjectTypeBadge(p.project_type)}`}>
                      {p.project_type || 'backend'}
                    </span>
                  </button>
                );
              })}
            </div>
          )}

          <button
            onClick={() => {
              if (!selectedProject && projects.length > 0) handleSelectProject(projects[0].id);
              navigateTab('overview');
            }}
            disabled={projects.length === 0}
            className={`w-full flex items-center gap-3 px-3.5 py-2.5 rounded-lg text-sm transition-all cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed ${
              activeTab === 'overview'
                ? 'bg-[#21262d] text-[#f0f6fc] border border-[#30363d] shadow-sm font-semibold'
                : 'text-[#8b949e] hover:text-[#f0f6fc] hover:bg-[#161b22] border border-transparent font-medium'
            }`}
          >
            <LayoutDashboard className="w-4.5 h-4.5 text-[#58a6ff]" />
            <span>Overview</span>
          </button>

          <button
            onClick={() => {
              if (!selectedProject && projects.length > 0) handleSelectProject(projects[0].id);
              navigateTab('logs');
            }}
            disabled={projects.length === 0}
            className={`w-full flex items-center gap-3 px-3.5 py-2.5 rounded-lg text-sm transition-all cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed ${
              activeTab === 'logs'
                ? 'bg-[#21262d] text-[#f0f6fc] border border-[#30363d] shadow-sm font-semibold'
                : 'text-[#8b949e] hover:text-[#f0f6fc] hover:bg-[#161b22] border border-transparent font-medium'
            }`}
          >
            <Terminal className="w-4.5 h-4.5 text-[#3fb950]" />
            <span>Logs</span>
          </button>

          {selectedProject?.project_type !== 'frontend' && (
            <button
              onClick={() => {
                if (!selectedProject && projects.length > 0) handleSelectProject(projects[0].id);
                navigateTab('api-tester');
              }}
              disabled={projects.length === 0}
              className={`w-full flex items-center gap-3 px-3.5 py-2.5 rounded-lg text-sm transition-all cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed ${
                activeTab === 'api-tester'
                  ? 'bg-[#21262d] text-[#f0f6fc] border border-[#30363d] shadow-sm font-semibold'
                  : 'text-[#8b949e] hover:text-[#f0f6fc] hover:bg-[#161b22] border border-transparent font-medium'
              }`}
            >
              <Zap className="w-4.5 h-4.5 text-[#3fb950]" />
              <span>API Tester</span>
            </button>
          )}

          <button
            onClick={() => {
              if (!selectedProject && projects.length > 0) handleSelectProject(projects[0].id);
              navigateTab('env');
            }}
            disabled={projects.length === 0}
            className={`w-full flex items-center gap-3 px-3.5 py-2.5 rounded-lg text-sm transition-all cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed ${
              activeTab === 'env'
                ? 'bg-[#21262d] text-[#f0f6fc] border border-[#30363d] shadow-sm font-semibold'
                : 'text-[#8b949e] hover:text-[#f0f6fc] hover:bg-[#161b22] border border-transparent font-medium'
            }`}
          >
            <Database className="w-4.5 h-4.5 text-[#bc8cff]" />
            <span>Environment Variables</span>
          </button>

          <button
            onClick={() => {
              if (!selectedProject && projects.length > 0) handleSelectProject(projects[0].id);
              navigateTab('settings');
            }}
            disabled={projects.length === 0}
            className={`w-full flex items-center gap-3 px-3.5 py-2.5 rounded-lg text-sm transition-all cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed ${
              activeTab === 'settings'
                ? 'bg-[#21262d] text-[#f0f6fc] border border-[#30363d] shadow-sm font-semibold'
                : 'text-[#8b949e] hover:text-[#f0f6fc] hover:bg-[#161b22] border border-transparent font-medium'
            }`}
          >
            <Settings className="w-4.5 h-4.5 text-[#d29922]" />
            <span>Settings</span>
          </button>

          <button
            onClick={() => navigateTab('platform-info')}
            className={`w-full flex items-center gap-3 px-3.5 py-2.5 rounded-lg text-sm transition-all cursor-pointer ${
              activeTab === 'platform-info'
                ? 'bg-[#21262d] text-[#f0f6fc] border border-[#30363d] shadow-sm font-semibold'
                : 'text-[#8b949e] hover:text-[#f0f6fc] hover:bg-[#161b22] border border-transparent font-medium'
            }`}
          >
            <Info className="w-4.5 h-4.5 text-[#58a6ff]" />
            <span>Platform Info</span>
          </button>
        </nav>
      </div>

      {/* Sidebar Bottom: User Profile */}
      <div className="p-3 border-t border-[#30363d] bg-[#161b22]/40">
        <div className="flex items-center justify-between p-2 rounded-lg hover:bg-[#161b22] transition-colors">
          <div className="flex items-center gap-2.5 min-w-0">
            {avatarUrl ? (
              <img 
                src={avatarUrl} 
                alt="GitHub Profile" 
                className="w-7 h-7 rounded-full border border-[#30363d] object-cover shrink-0" 
              />
            ) : (
              <div className="w-7 h-7 rounded-full bg-[#21262d] border border-[#30363d] flex items-center justify-center text-[#c9d1d9] shrink-0">
                <GithubIcon className="w-4 h-4" />
              </div>
            )}
            <div className="truncate">
              <div className="text-xs font-bold text-[#f0f6fc] truncate">
                {user?.user_metadata?.user_name || user?.user_metadata?.name || user?.email?.split('@')[0] || 'Developer'}
              </div>
            </div>
          </div>
          <button 
            onClick={handleLogout} 
            title="Log out" 
            className="text-[#8b949e] hover:text-[#f85149] p-1.5 rounded hover:bg-[#21262d] transition-colors cursor-pointer"
          >
            <LogOut className="w-4 h-4" />
          </button>
        </div>
      </div>
    </aside>
    </>
  );
}
