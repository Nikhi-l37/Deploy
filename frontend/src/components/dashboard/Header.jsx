import React from 'react';
import { Plus, Sparkles, Menu } from 'lucide-react';
import { getProjectTypeBadge } from '../../utils/helpers';

export default function Header({
  activeTab,
  setActiveTab,
  selectedProject,
  getProjectDisplayName,
  setDeployStep,
  setShowModal,
  onOpenAi,
  aiEnabled,
  onOpenMobileSidebar
}) {
  return (
    <header className="sticky top-0 z-20 bg-[#0d1117] border-b border-[#30363d] px-4 sm:px-8 py-3.5 flex items-center justify-between gap-4">
      <div className="flex items-center gap-3 min-w-0">
        {onOpenMobileSidebar && (
          <button
            type="button"
            onClick={onOpenMobileSidebar}
            className="md:hidden p-1.5 text-[#8b949e] hover:text-[#f0f6fc] rounded-md hover:bg-[#21262d] border border-[#30363d]"
            aria-label="Open menu"
          >
            <Menu className="w-4 h-4" />
          </button>
        )}
        {activeTab === 'projects' ? (
          <div className="flex items-center gap-2 font-mono text-sm">
            <span className="font-bold text-[#f0f6fc] text-base">All Projects</span>
          </div>
        ) : selectedProject ? (
          <div className="flex items-center gap-2 font-mono text-sm min-w-0">
            <span 
              className="text-[#8b949e] hover:text-[#c9d1d9] cursor-pointer transition-colors shrink-0"
              onClick={() => setActiveTab('projects')}
            >
              Projects
            </span>
            <span className="text-[#484f58] shrink-0">/</span>
            <span className="font-bold text-[#f0f6fc] text-base truncate">{getProjectDisplayName(selectedProject)}</span>
            <span className={`text-[10px] font-mono uppercase font-bold px-2 py-0.5 rounded border shrink-0 ${getProjectTypeBadge(selectedProject.project_type)}`}>
              {selectedProject.project_type || 'backend'}
            </span>
          </div>
        ) : (
          <div className="flex items-center gap-2 font-mono text-sm">
            <span className="font-bold text-[#f0f6fc] text-base">Dashboard</span>
          </div>
        )}
      </div>

      <div className="flex items-center gap-2.5 shrink-0">
        {aiEnabled && (
          <button
            type="button"
            onClick={() => onOpenAi?.()}
            className="btn btn-outline text-xs sm:text-sm font-semibold px-3.5 py-1.5 flex items-center gap-1.5 border-[#8957e5]/50 text-[#bc8cff] hover:text-[#f0f6fc] hover:border-[#bc8cff]"
          >
            <Sparkles className="w-4 h-4" /> Ask AI
          </button>
        )}
        <button 
          onClick={() => { setDeployStep(1); setShowModal(true); }} 
          className="btn btn-primary text-xs sm:text-sm font-semibold px-3.5 py-1.5 flex items-center gap-1.5 shadow-sm"
        >
          <Plus className="w-4 h-4" /> New Project
        </button>
      </div>
    </header>
  );
}
