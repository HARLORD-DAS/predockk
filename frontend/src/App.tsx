import React, { useCallback, useEffect, useState } from 'react'
import type { Session } from '@supabase/supabase-js'
import {
  Activity,
  AlertTriangle,
  Atom,
  BookOpen,
  CheckCircle2,
  Cpu,
  Crosshair,
  Database,
  Eye,
  FileText,
  FlaskConical,
  FolderPlus,
  History,
  LayoutDashboard,
  LogOut,
  RefreshCw,
  Settings as SettingsIcon,
  ShieldCheck,
  Trophy,
  Upload,
} from 'lucide-react'
import { apiFetch } from './lib/api'
import { supabase } from './lib/supabase'
import { AuthView } from './components/views/AuthView'
import { DashboardView } from './components/views/DashboardView'
import { ProteinWorkspaceView } from './components/views/ProteinWorkspaceView'
import { BindingSiteView } from './components/views/BindingSiteView'
import { LigandWorkspaceView } from './components/views/LigandWorkspaceView'
import { DockingWorkspaceView } from './components/views/DockingWorkspaceView'
import { InteractionsAndPyMOLView } from './components/views/InteractionsAndPyMOLView'
import { RankingLiteratureReportsView, type HealthStatus } from './components/views/RankingLiteratureReportsView'
import type { ProjectOverview, ResearchProject } from './types'

type ModuleId =
  | 'dashboard'
  | 'new_project'
  | 'protein_upload'
  | 'protein_validation'
  | 'binding_site'
  | 'ligand_library'
  | 'ligand_screening'
  | 'agent_monitor'
  | 'docking'
  | 'pymol_vis'
  | 'interactions'
  | 'ranking'
  | 'literature'
  | 'reports'
  | 'history'
  | 'settings'

const NAV_ITEMS: Array<{ id: ModuleId; label: string; icon: React.ComponentType<{ className?: string }> }> = [
  { id: 'dashboard', label: 'Project Dashboard', icon: LayoutDashboard },
  { id: 'new_project', label: 'New Research Project', icon: FolderPlus },
  { id: 'protein_upload', label: 'Protein Upload', icon: Upload },
  { id: 'protein_validation', label: 'Protein Validation', icon: ShieldCheck },
  { id: 'binding_site', label: 'Binding-Site ID', icon: Crosshair },
  { id: 'ligand_library', label: 'Ligand Library', icon: Database },
  { id: 'ligand_screening', label: 'Ligand Screening', icon: FlaskConical },
  { id: 'agent_monitor', label: 'Agent Monitor', icon: Cpu },
  { id: 'docking', label: 'Molecular Docking', icon: Atom },
  { id: 'pymol_vis', label: 'PyMOL Visualisation', icon: Eye },
  { id: 'interactions', label: 'Interaction Viewer', icon: Activity },
  { id: 'ranking', label: 'Ligand Ranking', icon: Trophy },
  { id: 'literature', label: 'Literature Research', icon: BookOpen },
  { id: 'reports', label: 'Research Reports', icon: FileText },
  { id: 'history', label: 'Project History', icon: History },
  { id: 'settings', label: 'Settings', icon: SettingsIcon },
]

export default function App() {
  const [session, setSession] = useState<Session | null>(null)
  const [activeModule, setActiveModule] = useState<ModuleId>('dashboard')
  const [projects, setProjects] = useState<ResearchProject[]>([])
  const [selectedProjectId, setSelectedProjectId] = useState<string | null>(null)
  const [overview, setOverview] = useState<ProjectOverview | null>(null)
  const [health, setHealth] = useState<HealthStatus | null>(null)
  const [selectedSiteId, setSelectedSiteId] = useState<string | null>(null)
  const [selectedResultId, setSelectedResultId] = useState<string | null>(null)
  const [bannerError, setBannerError] = useState<string | null>(null)
  const [bannerInfo, setBannerInfo] = useState<string | null>(null)
  const [refreshing, setRefreshing] = useState(false)

  useEffect(() => {
    fetch('/api/health')
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => d && setHealth(d))
      .catch(() => null)
  }, [])

  useEffect(() => {
    if (!supabase) return
    supabase.auth.getSession().then(({ data }) => setSession(data.session))
    const { data: listener } = supabase.auth.onAuthStateChange((_evt, newSession) => {
      setSession(newSession)
    })
    return () => listener.subscription.unsubscribe()
  }, [])

  const loadProjects = useCallback(async () => {
    if (!session) return
    try {
      const list = await apiFetch<ResearchProject[]>('/api/projects')
      setProjects(list)
      if (!selectedProjectId && list.length > 0) {
        setSelectedProjectId(list[0].id)
      }
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : 'Failed to load projects')
    }
  }, [session, selectedProjectId])

  const loadOverview = useCallback(async () => {
    if (!session || !selectedProjectId) {
      setOverview(null)
      return
    }
    setRefreshing(true)
    try {
      const data = await apiFetch<ProjectOverview>(`/api/projects/${selectedProjectId}/overview`)
      setOverview(data)
      if (data.binding_sites.length > 0 && !selectedSiteId) {
        setSelectedSiteId(data.binding_sites[0].id)
      }
      if (data.docking_results.length > 0 && !selectedResultId) {
        setSelectedResultId(data.docking_results[0].id)
      }
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : 'Failed to load project workspace')
    } finally {
      setRefreshing(false)
    }
  }, [session, selectedProjectId, selectedSiteId, selectedResultId])

  useEffect(() => {
    loadProjects()
  }, [loadProjects])

  useEffect(() => {
    loadOverview()
  }, [loadOverview])

  useEffect(() => {
    if (!supabase || !selectedProjectId) return
    const channel = supabase
      .channel(`predock-project-${selectedProjectId}`)
      .on(
        'postgres_changes',
        { event: '*', schema: 'public', table: 'agent_executions', filter: `project_id=eq.${selectedProjectId}` },
        () => loadOverview(),
      )
      .on(
        'postgres_changes',
        { event: '*', schema: 'public', table: 'docking_jobs', filter: `project_id=eq.${selectedProjectId}` },
        () => loadOverview(),
      )
      .on(
        'postgres_changes',
        { event: '*', schema: 'public', table: 'protein_analyses' },
        () => loadOverview(),
      )
      .subscribe()

    return () => {
      supabase?.removeChannel(channel)
    }
  }, [selectedProjectId, loadOverview])

  async function handleCreateProject(payload: { project_name: string; target_disease: string; description: string }) {
    const created = await apiFetch<ResearchProject>('/api/projects', {
      method: 'POST',
      body: JSON.stringify({
        project_name: payload.project_name,
        target_disease: payload.target_disease || null,
        description: payload.description || null,
      }),
    })
    await loadProjects()
    setSelectedProjectId(created.id)
    setActiveModule('protein_upload')
    setBannerInfo(`Created project "${created.project_name}".`)
  }

  async function handleDeleteProject(projectId: string) {
    await apiFetch(`/api/projects/${projectId}`, { method: 'DELETE' })
    if (selectedProjectId === projectId) {
      setSelectedProjectId(null)
      setOverview(null)
    }
    await loadProjects()
    setBannerInfo('Research project deleted.')
  }

  if (!session) {
    return <AuthView />
  }

  return (
    <div className="flex min-h-screen bg-slate-950 text-slate-100">
      <aside className="flex w-64 shrink-0 flex-col border-r border-slate-800 bg-slate-900/70">
        <div className="border-b border-slate-800 p-4">
          <div className="flex items-center gap-2.5">
            <Atom className="h-6 w-6 text-cyan-400" />
            <div>
              <div className="text-sm font-bold text-white">PreDock AI</div>
              <div className="max-w-[170px] truncate text-[11px] text-slate-400">{session.user.email}</div>
            </div>
          </div>
          <select
            value={selectedProjectId || ''}
            onChange={(e) => {
              setSelectedProjectId(e.target.value || null)
              setSelectedSiteId(null)
              setSelectedResultId(null)
            }}
            className="mt-3 w-full rounded-md border border-slate-700 bg-slate-950 px-2 py-1.5 text-xs text-slate-200"
          >
            <option value="">Select research project...</option>
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.project_name}
              </option>
            ))}
          </select>
        </div>

        <nav className="flex-1 space-y-0.5 overflow-y-auto p-2">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon
            const active = activeModule === item.id
            return (
              <button
                key={item.id}
                onClick={() => setActiveModule(item.id)}
                className={`flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-left text-xs font-medium transition ${
                  active ? 'bg-cyan-500/15 text-cyan-300' : 'text-slate-400 hover:bg-slate-800/60 hover:text-slate-200'
                }`}
              >
                <Icon className="h-4 w-4 shrink-0" />
                <span>{item.label}</span>
              </button>
            )
          })}
        </nav>

        <div className="border-t border-slate-800 p-3 space-y-2">
          <button
            onClick={loadOverview}
            className="flex w-full items-center justify-center gap-2 rounded-lg border border-slate-800 px-3 py-1.5 text-xs text-slate-300 hover:bg-slate-800"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${refreshing ? 'animate-spin' : ''}`} />
            Sync Workspace
          </button>
          <button
            onClick={() => supabase?.auth.signOut()}
            className="flex w-full items-center justify-center gap-2 rounded-lg border border-slate-700 px-3 py-2 text-xs text-slate-300 hover:bg-slate-800"
          >
            <LogOut className="h-3.5 w-3.5" />
            Sign Out
          </button>
        </div>
      </aside>

      <main className="flex-1 overflow-y-auto p-6">
        <div className="mx-auto max-w-6xl space-y-5">
          {bannerError && (
            <div className="flex items-center justify-between rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-200">
              <span className="flex items-center gap-2">
                <AlertTriangle className="h-4 w-4 shrink-0" />
                {bannerError}
              </span>
              <button onClick={() => setBannerError(null)} className="underline">
                Dismiss
              </button>
            </div>
          )}
          {bannerInfo && (
            <div className="flex items-center justify-between rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-4 py-2.5 text-xs text-emerald-200">
              <span className="flex items-center gap-2">
                <CheckCircle2 className="h-4 w-4 shrink-0" />
                {bannerInfo}
              </span>
              <button onClick={() => setBannerInfo(null)} className="underline">
                Dismiss
              </button>
            </div>
          )}

          {(activeModule === 'dashboard' || activeModule === 'new_project') && (
            <DashboardView
              mode={activeModule}
              projects={projects}
              selectedProjectId={selectedProjectId}
              overview={overview}
              onSelectProject={(id) => {
                setSelectedProjectId(id)
                setSelectedSiteId(null)
                setSelectedResultId(null)
              }}
              onCreateProject={handleCreateProject}
              onDeleteProject={handleDeleteProject}
              onNavigate={setActiveModule}
            />
          )}

          {(activeModule === 'protein_upload' || activeModule === 'protein_validation') && (
            <ProteinWorkspaceView
              mode={activeModule}
              selectedProjectId={selectedProjectId}
              overview={overview}
              onRefresh={loadOverview}
              onSuccess={(m) => {
                setBannerError(null)
                setBannerInfo(m)
                if (activeModule === 'protein_upload') setActiveModule('protein_validation')
              }}
              onError={setBannerError}
            />
          )}

          {activeModule === 'binding_site' && (
            <BindingSiteView
              overview={overview}
              selectedSiteId={selectedSiteId}
              onSelectSiteId={setSelectedSiteId}
              onRefresh={loadOverview}
              onSuccess={(m) => {
                setBannerError(null)
                setBannerInfo(m)
              }}
              onError={setBannerError}
            />
          )}

          {(activeModule === 'ligand_library' || activeModule === 'ligand_screening') && (
            <LigandWorkspaceView
              mode={activeModule}
              selectedProjectId={selectedProjectId}
              overview={overview}
              onRefresh={loadOverview}
              onSuccess={(m) => {
                setBannerError(null)
                setBannerInfo(m)
              }}
              onError={setBannerError}
            />
          )}

          {(activeModule === 'docking' || activeModule === 'agent_monitor') && (
            <DockingWorkspaceView
              mode={activeModule}
              selectedProjectId={selectedProjectId}
              overview={overview}
              onRefresh={loadOverview}
              onSuccess={(m) => {
                setBannerError(null)
                setBannerInfo(m)
              }}
              onError={setBannerError}
              onSelectResult={(rid) => {
                setSelectedResultId(rid)
                setActiveModule('interactions')
              }}
            />
          )}

          {(activeModule === 'pymol_vis' || activeModule === 'interactions') && (
            <InteractionsAndPyMOLView
              mode={activeModule}
              selectedProjectId={selectedProjectId}
              overview={overview}
              selectedResultId={selectedResultId}
              onSelectResultId={setSelectedResultId}
              onRefresh={loadOverview}
              onSuccess={(m) => {
                setBannerError(null)
                setBannerInfo(m)
              }}
              onError={setBannerError}
            />
          )}

          {(activeModule === 'ranking' ||
            activeModule === 'literature' ||
            activeModule === 'reports' ||
            activeModule === 'history' ||
            activeModule === 'settings') && (
            <RankingLiteratureReportsView
              mode={activeModule}
              selectedProjectId={selectedProjectId}
              overview={overview}
              health={health}
              onRefresh={loadOverview}
              onSuccess={(m) => {
                setBannerError(null)
                setBannerInfo(m)
              }}
              onError={setBannerError}
              onSelectResultAndOpenInteractions={(rid) => {
                setSelectedResultId(rid)
                setActiveModule('interactions')
              }}
            />
          )}
        </div>
      </main>
    </div>
  )
}
