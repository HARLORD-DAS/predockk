import React, { useCallback, useEffect, useMemo, useState } from 'react'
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
  Play,
  RefreshCw,
  Search,
  Settings as SettingsIcon,
  ShieldCheck,
  Trophy,
  Upload,
} from 'lucide-react'
import { apiFetch } from './lib/api'
import { isSupabaseFrontendConfigured, supabase } from './lib/supabase'
import { MolecularPocketViewer } from './components/MolecularPocketViewer'
import type {
  BindingSite,
  DockingResult,
  ProjectOverview,
  ResearchProject,
} from './types'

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

interface ExternalSearchHit {
  source: string
  pubchem_id: string | null
  chembl_id: string | null
  ligand_name: string
  smiles: string
  molecular_formula: string | null
  molecular_weight: number | null
}

interface HealthStatus {
  status: string
  supabase_configured: boolean
  vina_available: boolean
  pymol_available: boolean
  pymol_mcp_script_exists: boolean
}

export default function App() {
  const [session, setSession] = useState<Session | null>(null)
  const [authEmail, setAuthEmail] = useState('')
  const [authPassword, setAuthPassword] = useState('')
  const [authMode, setAuthMode] = useState<'signin' | 'signup'>('signin')
  const [authError, setAuthError] = useState<string | null>(null)

  const [activeModule, setActiveModule] = useState<ModuleId>('dashboard')
  const [projects, setProjects] = useState<ResearchProject[]>([])
  const [selectedProjectId, setSelectedProjectId] = useState<string | null>(null)
  const [overview, setOverview] = useState<ProjectOverview | null>(null)
  const [health, setHealth] = useState<HealthStatus | null>(null)
  const [bannerError, setBannerError] = useState<string | null>(null)
  const [bannerInfo, setBannerInfo] = useState<string | null>(null)
  const [busyLabel, setBusyLabel] = useState<string | null>(null)

  // Form states
  const [newProjectName, setNewProjectName] = useState('')
  const [newProjectDesc, setNewProjectDesc] = useState('')
  const [newProjectDisease, setNewProjectDisease] = useState('')

  const [proteinFile, setProteinFile] = useState<File | null>(null)
  const [preferredChain, setPreferredChain] = useState('')

  const [selectedSiteId, setSelectedSiteId] = useState<string | null>(null)
  const [siteEdits, setSiteEdits] = useState<Partial<BindingSite>>({})
  const [knownResiduesInput, setKnownResiduesInput] = useState('')

  const [ligandSearchQuery, setLigandSearchQuery] = useState('')
  const [externalHits, setExternalHits] = useState<ExternalSearchHit[]>([])
  const [ligandName, setLigandName] = useState('')
  const [ligandSmiles, setLigandSmiles] = useState('')
  const [ligandFile, setLigandFile] = useState<File | null>(null)

  const [dockProteinId, setDockProteinId] = useState('')
  const [dockLigandId, setDockLigandId] = useState('')
  const [dockSiteId, setDockSiteId] = useState('')
  const [exhaustiveness, setExhaustiveness] = useState(8)
  const [numModes, setNumModes] = useState(9)
  const [randomSeed, setRandomSeed] = useState(42)

  const [selectedResultId, setSelectedResultId] = useState<string | null>(null)
  const [litQuery, setLitQuery] = useState('')
  const [reportTitle, setReportTitle] = useState('PreDock AI Computational Screening Report')

  useEffect(() => {
    fetch('/api/health')
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => data && setHealth(data))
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
    if (!session || !selectedProjectId) return
    try {
      const data = await apiFetch<ProjectOverview>(`/api/projects/${selectedProjectId}/overview`)
      setOverview(data)
      if (data.proteins.length > 0 && !dockProteinId) setDockProteinId(data.proteins[0].id)
      if (data.ligands.length > 0 && !dockLigandId) setDockLigandId(data.ligands[0].id)
      if (data.binding_sites.length > 0 && !selectedSiteId) {
        const s = data.binding_sites[0]
        setSelectedSiteId(s.id)
        setDockSiteId(s.id)
        setSiteEdits(s)
      }
      if (data.docking_results.length > 0 && !selectedResultId) {
        setSelectedResultId(data.docking_results[0].id)
      }
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : 'Failed to load project workspace')
    }
  }, [session, selectedProjectId, dockProteinId, dockLigandId, selectedSiteId, selectedResultId])

  useEffect(() => {
    loadProjects()
  }, [loadProjects])

  useEffect(() => {
    loadOverview()
  }, [loadOverview])

  // Supabase Realtime subscription for live job & agent updates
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
      .subscribe()

    return () => {
      supabase?.removeChannel(channel)
    }
  }, [selectedProjectId, loadOverview])

  async function handleAuthSubmit(e: React.FormEvent) {
    e.preventDefault()
    if (!supabase) return
    setAuthError(null)
    const { error } =
      authMode === 'signin'
        ? await supabase.auth.signInWithPassword({ email: authEmail, password: authPassword })
        : await supabase.auth.signUp({ email: authEmail, password: authPassword })
    if (error) setAuthError(error.message)
  }

  async function handleCreateProject(e: React.FormEvent) {
    e.preventDefault()
    setBannerError(null)
    setBusyLabel('Creating research project...')
    try {
      const created = await apiFetch<ResearchProject>('/api/projects', {
        method: 'POST',
        body: JSON.stringify({
          project_name: newProjectName,
          description: newProjectDesc || null,
          target_disease: newProjectDisease || null,
        }),
      })
      setNewProjectName('')
      setNewProjectDesc('')
      setNewProjectDisease('')
      await loadProjects()
      setSelectedProjectId(created.id)
      setActiveModule('protein_upload')
      setBannerInfo(`Created project "${created.project_name}".`)
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : 'Project creation failed')
    } finally {
      setBusyLabel(null)
    }
  }

  async function handleProteinUpload(e: React.FormEvent) {
    e.preventDefault()
    if (!selectedProjectId || !proteinFile) return
    setBannerError(null)
    setBusyLabel('Uploading and running Biopython + Meeko protein validation...')
    try {
      const form = new FormData()
      form.append('file', proteinFile)
      if (preferredChain.trim()) form.append('preferred_chain', preferredChain.trim())
      await apiFetch(`/api/projects/${selectedProjectId}/proteins/upload`, {
        method: 'POST',
        body: form,
      })
      setProteinFile(null)
      await loadOverview()
      setActiveModule('protein_validation')
      setBannerInfo('Protein uploaded, validated, and candidate binding sites extracted.')
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : 'Protein upload failed')
    } finally {
      setBusyLabel(null)
    }
  }

  async function handleConfirmSite(statusVal: 'confirmed' | 'rejected') {
    if (!selectedSiteId) return
    setBannerError(null)
    setBusyLabel('Saving binding-site confirmation...')
    try {
      await apiFetch(`/api/binding-sites/${selectedSiteId}/confirm`, {
        method: 'PATCH',
        body: JSON.stringify({
          chain_id: siteEdits.chain_id || 'A',
          center_x: Number(siteEdits.center_x ?? 0),
          center_y: Number(siteEdits.center_y ?? 0),
          center_z: Number(siteEdits.center_z ?? 0),
          size_x: Number(siteEdits.size_x ?? 20),
          size_y: Number(siteEdits.size_y ?? 20),
          size_z: Number(siteEdits.size_z ?? 20),
          confirmation_status: statusVal,
        }),
      })
      await loadOverview()
      setBannerInfo(`Binding site marked as ${statusVal}.`)
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : 'Binding site update failed')
    } finally {
      setBusyLabel(null)
    }
  }

  async function handleDetectSiteWithResidues() {
    const prot = overview?.proteins[0]
    if (!prot) return
    setBannerError(null)
    setBusyLabel('Detecting binding site from structure & active-site residues...')
    try {
      const nums = knownResiduesInput
        .split(/[,\s]+/)
        .map((s) => Number(s.trim()))
        .filter((n) => Number.isInteger(n) && n > 0)
      await apiFetch(`/api/proteins/${prot.id}/binding-sites/detect`, {
        method: 'POST',
        body: JSON.stringify({ known_residue_numbers: nums.length ? nums : null }),
      })
      await loadOverview()
      setBannerInfo('Binding-site candidates updated from structure.')
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : 'Pocket detection failed')
    } finally {
      setBusyLabel(null)
    }
  }

  async function handleSearchExternalLigands(e: React.FormEvent) {
    e.preventDefault()
    if (!ligandSearchQuery.trim()) return
    setBusyLabel('Searching PubChem & ChEMBL...')
    setBannerError(null)
    try {
      const res = await apiFetch<{ results: ExternalSearchHit[] }>(
        `/api/ligands/search?q=${encodeURIComponent(ligandSearchQuery.trim())}`,
      )
      setExternalHits(res.results)
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : 'Ligand search failed')
    } finally {
      setBusyLabel(null)
    }
  }

  async function handleAddLigand(hit?: ExternalSearchHit) {
    if (!selectedProjectId) return
    setBusyLabel('Validating ligand with RDKit & preparing PDBQT with Meeko...')
    setBannerError(null)
    try {
      await apiFetch(`/api/projects/${selectedProjectId}/ligands`, {
        method: 'POST',
        body: JSON.stringify({
          ligand_name: hit ? hit.ligand_name : ligandName,
          smiles: hit ? hit.smiles : ligandSmiles,
          pubchem_id: hit?.pubchem_id ?? null,
          chembl_id: hit?.chembl_id ?? null,
        }),
      })
      if (!hit) {
        setLigandName('')
        setLigandSmiles('')
      }
      await loadOverview()
      setBannerInfo('Ligand validated, 3D conformer generated, and PDBQT stored.')
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : 'Ligand preparation failed')
    } finally {
      setBusyLabel(null)
    }
  }

  async function handleUploadLigandFile(e: React.FormEvent) {
    e.preventDefault()
    if (!selectedProjectId || !ligandFile) return
    setBusyLabel('Validating uploaded SDF/MOL ligand...')
    setBannerError(null)
    try {
      const form = new FormData()
      form.append('file', ligandFile)
      if (ligandName.trim()) form.append('ligand_name', ligandName.trim())
      await apiFetch(`/api/projects/${selectedProjectId}/ligands/upload`, {
        method: 'POST',
        body: form,
      })
      setLigandFile(null)
      await loadOverview()
      setBannerInfo('Uploaded ligand validated and prepared for docking.')
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : 'Ligand upload failed')
    } finally {
      setBusyLabel(null)
    }
  }

  async function handleLaunchDocking(e: React.FormEvent) {
    e.preventDefault()
    if (!selectedProjectId || !dockProteinId || !dockLigandId || !dockSiteId) return
    setBusyLabel('Submitting AutoDock Vina docking job...')
    setBannerError(null)
    try {
      await apiFetch(`/api/projects/${selectedProjectId}/docking-jobs`, {
        method: 'POST',
        body: JSON.stringify({
          protein_id: dockProteinId,
          ligand_id: dockLigandId,
          binding_site_id: dockSiteId,
          exhaustiveness,
          num_modes: numModes,
          random_seed: randomSeed,
        }),
      })
      await loadOverview()
      setBannerInfo('Docking job queued. Realtime monitor will update automatically.')
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : 'Failed to start docking job')
    } finally {
      setBusyLabel(null)
    }
  }

  async function handlePyMOLVisualise(resultId?: string) {
    if (!selectedProjectId || !overview?.proteins[0]) return
    setBusyLabel('Rendering molecular complex with PyMOL...')
    setBannerError(null)
    try {
      await apiFetch(`/api/projects/${selectedProjectId}/visualise`, {
        method: 'POST',
        body: JSON.stringify({
          protein_id: overview.proteins[0].id,
          docking_result_id: resultId || null,
          binding_site_id: selectedSiteId,
        }),
      })
      await loadOverview()
      setActiveModule('pymol_vis')
      setBannerInfo('PyMOL visualisation generated and stored in Supabase Storage.')
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : 'PyMOL visualisation failed')
    } finally {
      setBusyLabel(null)
    }
  }

  async function handleLiteratureSearch(e: React.FormEvent) {
    e.preventDefault()
    if (!selectedProjectId || !litQuery.trim()) return
    setBusyLabel('Searching Europe PMC scientific literature...')
    setBannerError(null)
    try {
      await apiFetch(`/api/projects/${selectedProjectId}/literature/search`, {
        method: 'POST',
        body: JSON.stringify({ query: litQuery.trim(), limit: 8 }),
      })
      await loadOverview()
      setBannerInfo('Literature references saved to project.')
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : 'Literature search failed')
    } finally {
      setBusyLabel(null)
    }
  }

  async function handleGenerateReport() {
    if (!selectedProjectId) return
    setBusyLabel('Generating PDF computational screening report...')
    setBannerError(null)
    try {
      await apiFetch(`/api/projects/${selectedProjectId}/reports`, {
        method: 'POST',
        body: JSON.stringify({ report_title: reportTitle }),
      })
      await loadOverview()
      setBannerInfo('Research report PDF generated and uploaded to Supabase Storage.')
    } catch (err) {
      setBannerError(err instanceof Error ? err.message : 'Report generation failed')
    } finally {
      setBusyLabel(null)
    }
  }

  const rankedLigands = useMemo(() => {
    if (!overview) return []
    const ligMap = new Map(overview.ligands.map((l) => [l.id, l]))
    const jobMap = new Map(overview.docking_jobs.map((j) => [j.id, j]))
    const bestByLigand = new Map<string, { score: number; result: DockingResult }>()
    for (const res of overview.docking_results) {
      const job = jobMap.get(res.docking_job_id)
      if (!job) continue
      const existing = bestByLigand.get(job.ligand_id)
      if (!existing || res.docking_score < existing.score) {
        bestByLigand.set(job.ligand_id, { score: res.docking_score, result: res })
      }
    }
    return Array.from(bestByLigand.entries())
      .map(([lid, entry]) => {
        const lig = ligMap.get(lid)
        const inter = overview.interactions.find((i) => i.docking_result_id === entry.result.id)
        return {
          ligand: lig,
          result: entry.result,
          score: entry.score,
          hbonds: inter?.hydrogen_bonds.length ?? 0,
          contacts: inter?.interacting_residues.length ?? 0,
        }
      })
      .sort((a, b) => a.score - b.score)
  }, [overview])

  const selectedSite = overview?.binding_sites.find((s) => s.id === selectedSiteId) ?? null
  const selectedResult = overview?.docking_results.find((r) => r.id === selectedResultId) ?? null
  const selectedInteraction = overview?.interactions.find((i) => i.docking_result_id === selectedResultId) ?? null

  // Module 1: User Authentication Gate
  if (!isSupabaseFrontendConfigured || !session) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-950 p-6">
        <div className="w-full max-w-md rounded-2xl border border-slate-800 bg-slate-900 p-8 shadow-2xl">
          <div className="mb-6 flex items-center gap-3">
            <div className="rounded-xl bg-cyan-500/15 p-3 text-cyan-400">
              <Atom className="h-7 w-7" />
            </div>
            <div>
              <h1 className="text-xl font-bold text-white">PreDock AI</h1>
              <p className="text-xs text-slate-400">Structure-Based Molecular Docking Platform</p>
            </div>
          </div>

          {!isSupabaseFrontendConfigured ? (
            <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-4 text-sm text-amber-200">
              <p className="font-semibold">Supabase environment variables not configured</p>
              <p className="mt-1 text-xs text-amber-100/80">
                Set <code>VITE_SUPABASE_URL</code> and <code>VITE_SUPABASE_ANON_KEY</code> in{' '}
                <code>frontend/.env.local</code> using your existing Supabase project credentials, then restart Vite.
              </p>
            </div>
          ) : (
            <form onSubmit={handleAuthSubmit} className="space-y-4">
              <div className="flex gap-2 rounded-lg bg-slate-950 p-1 text-xs">
                <button
                  type="button"
                  onClick={() => setAuthMode('signin')}
                  className={`flex-1 rounded-md py-2 font-medium ${
                    authMode === 'signin' ? 'bg-cyan-600 text-white' : 'text-slate-400'
                  }`}
                >
                  Sign In
                </button>
                <button
                  type="button"
                  onClick={() => setAuthMode('signup')}
                  className={`flex-1 rounded-md py-2 font-medium ${
                    authMode === 'signup' ? 'bg-cyan-600 text-white' : 'text-slate-400'
                  }`}
                >
                  Create Account
                </button>
              </div>
              {authError && (
                <div className="rounded border border-rose-500/40 bg-rose-500/10 p-2 text-xs text-rose-200">
                  {authError}
                </div>
              )}
              <div>
                <label className="mb-1 block text-xs text-slate-400">Email</label>
                <input
                  type="email"
                  required
                  value={authEmail}
                  onChange={(e) => setAuthEmail(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs text-slate-400">Password</label>
                <input
                  type="password"
                  required
                  value={authPassword}
                  onChange={(e) => setAuthPassword(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                />
              </div>
              <button
                type="submit"
                className="w-full rounded-lg bg-cyan-600 py-2.5 text-sm font-semibold text-white hover:bg-cyan-500"
              >
                {authMode === 'signin' ? 'Sign In with Supabase Auth' : 'Register Researcher Account'}
              </button>
            </form>
          )}
        </div>
      </div>
    )
  }

  return (
    <div className="flex min-h-screen bg-slate-950 text-slate-100">
      {/* Sidebar */}
      <aside className="flex w-64 flex-col border-r border-slate-800 bg-slate-900/70">
        <div className="border-b border-slate-800 p-4">
          <div className="flex items-center gap-2.5">
            <Atom className="h-6 w-6 text-cyan-400" />
            <div>
              <div className="text-sm font-bold text-white">PreDock AI</div>
              <div className="text-[11px] text-slate-400">{session.user.email}</div>
            </div>
          </div>
          <select
            value={selectedProjectId || ''}
            onChange={(e) => setSelectedProjectId(e.target.value)}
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

        <div className="border-t border-slate-800 p-3">
          <button
            onClick={() => supabase?.auth.signOut()}
            className="flex w-full items-center justify-center gap-2 rounded-lg border border-slate-700 px-3 py-2 text-xs text-slate-300 hover:bg-slate-800"
          >
            <LogOut className="h-3.5 w-3.5" />
            Sign Out
          </button>
        </div>
      </aside>

      {/* Main Content */}
      <main className="flex-1 overflow-y-auto p-6">
        <div className="mx-auto max-w-6xl space-y-5">
          {busyLabel && (
            <div className="flex items-center gap-2 rounded-lg border border-cyan-500/40 bg-cyan-500/10 px-4 py-2.5 text-xs text-cyan-200">
              <RefreshCw className="h-4 w-4 animate-spin" />
              <span>{busyLabel}</span>
            </div>
          )}
          {bannerError && (
            <div className="flex items-center justify-between rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-200">
              <span className="flex items-center gap-2">
                <AlertTriangle className="h-4 w-4" />
                {bannerError}
              </span>
              <button onClick={() => setBannerError(null)} className="text-rose-300 underline">
                Dismiss
              </button>
            </div>
          )}
          {bannerInfo && (
            <div className="flex items-center justify-between rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-4 py-2.5 text-xs text-emerald-200">
              <span className="flex items-center gap-2">
                <CheckCircle2 className="h-4 w-4" />
                {bannerInfo}
              </span>
              <button onClick={() => setBannerInfo(null)} className="text-emerald-300 underline">
                Dismiss
              </button>
            </div>
          )}

          {/* 2. Dashboard */}
          {activeModule === 'dashboard' && (
            <section className="space-y-4">
              <div className="flex items-center justify-between">
                <h2 className="text-xl font-bold">Research Project Dashboard</h2>
                <button
                  onClick={() => setActiveModule('new_project')}
                  className="rounded-lg bg-cyan-600 px-3 py-2 text-xs font-semibold text-white hover:bg-cyan-500"
                >
                  + New Project
                </button>
              </div>
              <div className="grid gap-4 sm:grid-cols-4">
                <StatCard label="Proteins" value={overview?.proteins.length ?? 0} />
                <StatCard label="Confirmed Pockets" value={overview?.binding_sites.filter((s) => s.confirmation_status === 'confirmed').length ?? 0} />
                <StatCard label="Prepared Ligands" value={overview?.ligands.length ?? 0} />
                <StatCard label="Docking Jobs" value={overview?.docking_jobs.length ?? 0} />
              </div>
              <div className="grid gap-3 md:grid-cols-2">
                {projects.map((p) => (
                  <div
                    key={p.id}
                    onClick={() => setSelectedProjectId(p.id)}
                    className={`cursor-pointer rounded-xl border p-4 transition ${
                      p.id === selectedProjectId ? 'border-cyan-500 bg-slate-900' : 'border-slate-800 bg-slate-900/50 hover:border-slate-700'
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <h3 className="font-semibold text-white">{p.project_name}</h3>
                      <span className="rounded bg-slate-800 px-2 py-0.5 text-[11px] text-cyan-300">{p.status}</span>
                    </div>
                    <p className="mt-1 text-xs text-slate-400">{p.target_disease || 'No target disease specified'}</p>
                    <p className="mt-2 text-xs text-slate-500">{p.description || 'No description'}</p>
                  </div>
                ))}
              </div>
            </section>
          )}

          {/* 3. New Project */}
          {activeModule === 'new_project' && (
            <section className="max-w-xl rounded-xl border border-slate-800 bg-slate-900 p-6">
              <h2 className="mb-4 text-lg font-bold">New Research Project</h2>
              <form onSubmit={handleCreateProject} className="space-y-4">
                <div>
                  <label className="mb-1 block text-xs text-slate-400">Project Name</label>
                  <input
                    required
                    value={newProjectName}
                    onChange={(e) => setNewProjectName(e.target.value)}
                    placeholder="e.g., EGFR Kinase Inhibitor Screen"
                    className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs text-slate-400">Target Disease / Indication</label>
                  <input
                    value={newProjectDisease}
                    onChange={(e) => setNewProjectDisease(e.target.value)}
                    placeholder="e.g., Non-small cell lung cancer"
                    className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs text-slate-400">Description</label>
                  <textarea
                    rows={3}
                    value={newProjectDesc}
                    onChange={(e) => setNewProjectDesc(e.target.value)}
                    className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm"
                  />
                </div>
                <button type="submit" className="rounded-lg bg-cyan-600 px-4 py-2 text-sm font-semibold text-white">
                  Create Project
                </button>
              </form>
            </section>
          )}

          {/* 4. Protein Upload */}
          {activeModule === 'protein_upload' && (
            <section className="max-w-xl rounded-xl border border-slate-800 bg-slate-900 p-6">
              <h2 className="mb-2 text-lg font-bold">Protein Structure Upload</h2>
              <p className="mb-4 text-xs text-slate-400">
                Supported formats: <code>.pdb</code>, <code>.cif</code>, <code>.mmcif</code>, <code>.pdbqt</code>. Original files are preserved in private Supabase Storage.
              </p>
              <form onSubmit={handleProteinUpload} className="space-y-4">
                <input
                  type="file"
                  accept=".pdb,.cif,.mmcif,.pdbqt"
                  required
                  onChange={(e) => setProteinFile(e.target.files?.[0] || null)}
                  className="block w-full rounded-lg border border-slate-700 bg-slate-950 p-3 text-xs"
                />
                <div>
                  <label className="mb-1 block text-xs text-slate-400">Preferred Chain (optional)</label>
                  <input
                    value={preferredChain}
                    onChange={(e) => setPreferredChain(e.target.value)}
                    placeholder="Auto-select largest protein chain if blank"
                    className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm"
                  />
                </div>
                <button
                  type="submit"
                  disabled={!selectedProjectId || !proteinFile}
                  className="rounded-lg bg-cyan-600 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50"
                >
                  Upload & Validate Protein
                </button>
              </form>
            </section>
          )}

          {/* 5. Protein Validation Workspace */}
          {activeModule === 'protein_validation' && (
            <section className="space-y-4">
              <h2 className="text-lg font-bold">Protein Validation Workspace</h2>
              {overview?.proteins.map((prot) => {
                const analysis = overview.analyses.find((a) => a.protein_id === prot.id)
                const warnings = analysis?.quality_report.warnings || []
                return (
                  <div key={prot.id} className="rounded-xl border border-slate-800 bg-slate-900 p-5 space-y-3">
                    <div className="flex items-center justify-between">
                      <div>
                        <h3 className="font-semibold text-white">
                          {prot.protein_name} ({prot.original_filename})
                        </h3>
                        <p className="text-xs text-slate-400">
                          Format: {prot.structure_format.toUpperCase()} • Selected Chain: {prot.selected_chain || 'N/A'} • Version: v{prot.structure_version}
                        </p>
                      </div>
                      <span className="rounded-full bg-cyan-500/15 px-3 py-1 text-xs font-medium text-cyan-300">
                        {prot.validation_status}
                      </span>
                    </div>
                    {analysis && (
                      <>
                        <div className="grid gap-3 sm:grid-cols-4 text-xs">
                          <StatCard label="Total Atoms" value={analysis.quality_report.total_atoms ?? analysis.quality_report.atom_count ?? 0} />
                          <StatCard label="Missing Residues" value={analysis.missing_residues.length} />
                          <StatCard label="Missing-Atom Residues" value={analysis.missing_atoms.length} />
                          <StatCard label="Co-crystallised Ligands" value={analysis.quality_report.cocrystallized_ligand_count ?? 0} />
                        </div>
                        {warnings.length > 0 && (
                          <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-200">
                            <div className="mb-1 font-semibold">Structural Quality Observations</div>
                            <ul className="list-disc space-y-1 pl-4">
                              {warnings.map((w, idx) => (
                                <li key={idx}>{w}</li>
                              ))}
                            </ul>
                          </div>
                        )}
                      </>
                    )}
                  </div>
                )
              })}
            </section>
          )}

          {/* 6. Binding-Site Identification Workspace */}
          {activeModule === 'binding_site' && (
            <section className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-lg font-bold">Binding-Site Identification & Confirmation</h2>
                <div className="flex items-center gap-2">
                  <input
                    value={knownResiduesInput}
                    onChange={(e) => setKnownResiduesInput(e.target.value)}
                    placeholder="Active residues e.g. 745, 790, 855"
                    className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs"
                  />
                  <button
                    onClick={handleDetectSiteWithResidues}
                    className="rounded-lg border border-cyan-500/50 px-3 py-1.5 text-xs text-cyan-300 hover:bg-cyan-500/10"
                  >
                    Detect Pockets
                  </button>
                </div>
              </div>
              <div className="grid gap-4 lg:grid-cols-2">
                <div className="space-y-3">
                  {overview?.binding_sites.map((site) => (
                    <div
                      key={site.id}
                      onClick={() => {
                        setSelectedSiteId(site.id)
                        setDockSiteId(site.id)
                        setSiteEdits(site)
                      }}
                      className={`cursor-pointer rounded-xl border p-4 text-xs ${
                        site.id === selectedSiteId ? 'border-cyan-500 bg-slate-900' : 'border-slate-800 bg-slate-900/60'
                      }`}
                    >
                      <div className="flex items-center justify-between">
                        <span className="font-semibold text-white">{site.identification_method}</span>
                        <span className="rounded bg-slate-800 px-2 py-0.5 text-cyan-300">{site.confirmation_status}</span>
                      </div>
                      <p className="mt-1 text-slate-400">
                        Center ({site.center_x}, {site.center_y}, {site.center_z}) • Box {site.size_x}×{site.size_y}×{site.size_z} Å
                      </p>
                      {site.limitations && <p className="mt-1 text-amber-300/90">{site.limitations}</p>}
                    </div>
                  ))}
                  {selectedSite && (
                    <div className="rounded-xl border border-slate-800 bg-slate-900 p-4 space-y-3 text-xs">
                      <div className="font-semibold text-white">Confirm / Adjust Search Box</div>
                      <div className="grid grid-cols-3 gap-2">
                        {(['center_x', 'center_y', 'center_z', 'size_x', 'size_y', 'size_z'] as const).map((field) => (
                          <label key={field} className="block">
                            <span className="text-slate-400">{field}</span>
                            <input
                              type="number"
                              step="0.1"
                              value={Number(siteEdits[field] ?? selectedSite[field])}
                              onChange={(e) => setSiteEdits({ ...siteEdits, [field]: Number(e.target.value) })}
                              className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs"
                            />
                          </label>
                        ))}
                      </div>
                      <div className="flex gap-2">
                        <button
                          onClick={() => handleConfirmSite('confirmed')}
                          className="rounded-lg bg-emerald-600 px-3 py-2 font-semibold text-white hover:bg-emerald-500"
                        >
                          Confirm Binding Site
                        </button>
                        <button
                          onClick={() => handleConfirmSite('rejected')}
                          className="rounded-lg border border-rose-500/50 px-3 py-2 text-rose-300"
                        >
                          Reject
                        </button>
                      </div>
                    </div>
                  )}
                </div>
                <MolecularPocketViewer site={selectedSite} />
              </div>
            </section>
          )}

          {/* 7. Ligand Library */}
          {activeModule === 'ligand_library' && (
            <section className="space-y-4">
              <h2 className="text-lg font-bold">Ligand Library (PubChem, ChEMBL, SMILES, SDF/MOL)</h2>
              <form onSubmit={handleSearchExternalLigands} className="flex gap-2">
                <input
                  value={ligandSearchQuery}
                  onChange={(e) => setLigandSearchQuery(e.target.value)}
                  placeholder="Search PubChem & ChEMBL by compound name (e.g., erlotinib, imatinib, aspirin)"
                  className="flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm"
                />
                <button type="submit" className="flex items-center gap-1.5 rounded-lg bg-cyan-600 px-4 py-2 text-sm font-semibold">
                  <Search className="h-4 w-4" />
                  Search
                </button>
              </form>
              {externalHits.length > 0 && (
                <div className="rounded-xl border border-slate-800 bg-slate-900 p-4 space-y-2">
                  {externalHits.map((h, i) => (
                    <div key={i} className="flex items-center justify-between border-b border-slate-800 pb-2 text-xs">
                      <div>
                        <span className="font-semibold text-white">{h.ligand_name}</span>{' '}
                        <span className="text-cyan-400">[{h.source} {h.pubchem_id || h.chembl_id}]</span>
                        <div className="text-slate-400">{h.smiles}</div>
                      </div>
                      <button
                        onClick={() => handleAddLigand(h)}
                        className="rounded bg-cyan-600 px-3 py-1 font-medium text-white"
                      >
                        Prepare & Add
                      </button>
                    </div>
                  ))}
                </div>
              )}

              <div className="grid gap-4 md:grid-cols-2">
                <div className="rounded-xl border border-slate-800 bg-slate-900 p-4 space-y-3">
                  <h3 className="text-sm font-semibold">Add Ligand from SMILES</h3>
                  <input
                    value={ligandName}
                    onChange={(e) => setLigandName(e.target.value)}
                    placeholder="Ligand name"
                    className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-xs"
                  />
                  <input
                    value={ligandSmiles}
                    onChange={(e) => setLigandSmiles(e.target.value)}
                    placeholder="SMILES string"
                    className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-xs"
                  />
                  <button
                    onClick={() => handleAddLigand()}
                    disabled={!ligandSmiles.trim()}
                    className="rounded-lg bg-cyan-600 px-3 py-2 text-xs font-semibold text-white disabled:opacity-50"
                  >
                    Validate & Prepare SMILES
                  </button>
                </div>

                <form onSubmit={handleUploadLigandFile} className="rounded-xl border border-slate-800 bg-slate-900 p-4 space-y-3">
                  <h3 className="text-sm font-semibold">Upload SDF / MOL / SMI File</h3>
                  <input
                    type="file"
                    accept=".sdf,.mol,.smi,.smiles"
                    onChange={(e) => setLigandFile(e.target.files?.[0] || null)}
                    className="w-full rounded border border-slate-700 bg-slate-950 p-2 text-xs"
                  />
                  <button
                    type="submit"
                    disabled={!ligandFile}
                    className="rounded-lg bg-cyan-600 px-3 py-2 text-xs font-semibold text-white disabled:opacity-50"
                  >
                    Upload & Prepare Ligand
                  </button>
                </form>
              </div>
            </section>
          )}

          {/* 8. Ligand Screening Workspace */}
          {activeModule === 'ligand_screening' && (
            <section className="space-y-4">
              <h2 className="text-lg font-bold">Ligand Screening & RDKit Descriptors</h2>
              <div className="overflow-x-auto rounded-xl border border-slate-800 bg-slate-900">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-slate-800 bg-slate-950 text-slate-400">
                    <tr>
                      <th className="p-3">Name</th>
                      <th className="p-3">Formula</th>
                      <th className="p-3">MW</th>
                      <th className="p-3">cLogP</th>
                      <th className="p-3">HBD/HBA</th>
                      <th className="p-3">TPSA</th>
                      <th className="p-3">QED</th>
                      <th className="p-3">Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {overview?.ligands.map((l) => (
                      <tr key={l.id} className="border-b border-slate-800/60">
                        <td className="p-3 font-medium text-white">{l.ligand_name}</td>
                        <td className="p-3">{l.molecular_formula}</td>
                        <td className="p-3">{l.molecular_weight}</td>
                        <td className="p-3">{String(l.descriptors?.clogp ?? '-')}</td>
                        <td className="p-3">{`${l.descriptors?.hbd ?? '-'} / ${l.descriptors?.hba ?? '-'}`}</td>
                        <td className="p-3">{String(l.descriptors?.tpsa ?? '-')}</td>
                        <td className="p-3">{String(l.descriptors?.qed ?? '-')}</td>
                        <td className="p-3 text-emerald-300">{l.validation_status}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}

          {/* 9. Agent Orchestration Monitor */}
          {activeModule === 'agent_monitor' && (
            <section className="space-y-4">
              <div className="flex items-center justify-between">
                <h2 className="text-lg font-bold">Agent Orchestration Monitor (Supabase Realtime)</h2>
                <button onClick={loadOverview} className="rounded border border-slate-700 px-3 py-1 text-xs">
                  Refresh
                </button>
              </div>
              <div className="space-y-2">
                {overview?.agent_executions.map((ex) => (
                  <div key={ex.id} className="rounded-lg border border-slate-800 bg-slate-900 p-3 text-xs">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-white">
                        {ex.agent_name} — <span className="text-slate-300">{ex.task}</span>
                      </span>
                      <span
                        className={`rounded px-2 py-0.5 ${
                          ex.execution_status === 'completed'
                            ? 'bg-emerald-500/15 text-emerald-300'
                            : ex.execution_status === 'failed'
                              ? 'bg-rose-500/15 text-rose-300'
                              : 'bg-cyan-500/15 text-cyan-300'
                        }`}
                      >
                        {ex.execution_status}
                      </span>
                    </div>
                    {ex.error_message && <p className="mt-1 text-rose-300">{ex.error_message}</p>}
                  </div>
                ))}
              </div>
            </section>
          )}

          {/* 10. Molecular Docking Workspace */}
          {activeModule === 'docking' && (
            <section className="space-y-4">
              <h2 className="text-lg font-bold">Molecular Docking Workspace (AutoDock Vina)</h2>
              <form onSubmit={handleLaunchDocking} className="grid gap-3 rounded-xl border border-slate-800 bg-slate-900 p-5 md:grid-cols-3 text-xs">
                <select value={dockProteinId} onChange={(e) => setDockProteinId(e.target.value)} className="rounded border border-slate-700 bg-slate-950 p-2">
                  <option value="">Select validated protein...</option>
                  {overview?.proteins.map((p) => (
                    <option key={p.id} value={p.id}>{p.protein_name}</option>
                  ))}
                </select>
                <select value={dockSiteId} onChange={(e) => setDockSiteId(e.target.value)} className="rounded border border-slate-700 bg-slate-950 p-2">
                  <option value="">Select confirmed binding site...</option>
                  {overview?.binding_sites.map((s) => (
                    <option key={s.id} value={s.id}>{s.identification_method} ({s.confirmation_status})</option>
                  ))}
                </select>
                <select value={dockLigandId} onChange={(e) => setDockLigandId(e.target.value)} className="rounded border border-slate-700 bg-slate-950 p-2">
                  <option value="">Select prepared ligand...</option>
                  {overview?.ligands.map((l) => (
                    <option key={l.id} value={l.id}>{l.ligand_name}</option>
                  ))}
                </select>
                <label>
                  <span className="text-slate-400">Exhaustiveness</span>
                  <input type="number" min={1} max={32} value={exhaustiveness} onChange={(e) => setExhaustiveness(Number(e.target.value))} className="mt-1 w-full rounded border border-slate-700 bg-slate-950 p-2" />
                </label>
                <label>
                  <span className="text-slate-400">Num Modes</span>
                  <input type="number" min={1} max={20} value={numModes} onChange={(e) => setNumModes(Number(e.target.value))} className="mt-1 w-full rounded border border-slate-700 bg-slate-950 p-2" />
                </label>
                <label>
                  <span className="text-slate-400">Random Seed</span>
                  <input type="number" value={randomSeed} onChange={(e) => setRandomSeed(Number(e.target.value))} className="mt-1 w-full rounded border border-slate-700 bg-slate-950 p-2" />
                </label>
                <button type="submit" className="md:col-span-3 flex items-center justify-center gap-2 rounded-lg bg-cyan-600 py-2.5 font-semibold text-white">
                  <Play className="h-4 w-4" />
                  Run AutoDock Vina Job
                </button>
              </form>

              <div className="space-y-2">
                {overview?.docking_jobs.map((job) => (
                  <div key={job.id} className="rounded-lg border border-slate-800 bg-slate-900 p-4 text-xs">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold">Job {job.id.slice(0, 8)} • {job.software_version || 'AutoDock Vina'}</span>
                      <span className="rounded bg-slate-800 px-2 py-0.5 text-cyan-300">{job.execution_status}</span>
                    </div>
                    {job.execution_logs && (
                      <pre className="mt-2 max-h-32 overflow-auto rounded bg-slate-950 p-2 text-[11px] text-slate-400">{job.execution_logs}</pre>
                    )}
                  </div>
                ))}
              </div>
            </section>
          )}

          {/* 11. PyMOL Visualisation Workspace */}
          {activeModule === 'pymol_vis' && (
            <section className="space-y-4">
              <div className="flex items-center justify-between">
                <h2 className="text-lg font-bold">PyMOL Visualisation Workspace</h2>
                <button
                  onClick={() => handlePyMOLVisualise(selectedResultId || undefined)}
                  className="rounded-lg bg-cyan-600 px-3 py-2 text-xs font-semibold text-white"
                >
                  Render Complex with PyMOL
                </button>
              </div>
              <div className="grid gap-4 md:grid-cols-2">
                {overview?.visualisations.map((v) => (
                  <div key={v.id} className="rounded-xl border border-slate-800 bg-slate-900 p-4 space-y-2">
                    {v.image_signed_url ? (
                      <img src={v.image_signed_url} alt="PyMOL molecular complex" className="w-full rounded-lg border border-slate-800" />
                    ) : (
                      <div className="p-6 text-xs text-slate-400">Image unavailable</div>
                    )}
                    <div className="text-xs text-slate-400">Mode: {String(v.visualisation_metadata?.mode ?? 'pymol')}</div>
                  </div>
                ))}
              </div>
            </section>
          )}

          {/* 12. Interaction Viewer */}
          {activeModule === 'interactions' && (
            <section className="space-y-4">
              <h2 className="text-lg font-bold">Protein–Ligand Interaction Viewer</h2>
              <select
                value={selectedResultId || ''}
                onChange={(e) => setSelectedResultId(e.target.value)}
                className="rounded border border-slate-700 bg-slate-950 p-2 text-xs"
              >
                {overview?.docking_results.map((r) => (
                  <option key={r.id} value={r.id}>
                    Pose #{r.pose_number} — {r.docking_score} kcal/mol
                  </option>
                ))}
              </select>
              {selectedInteraction && selectedResult && (
                <div className="grid gap-4 md:grid-cols-2 text-xs">
                  <div className="rounded-xl border border-slate-800 bg-slate-900 p-4 space-y-2">
                    <h3 className="font-semibold text-white">Hydrogen Bonds ({selectedInteraction.hydrogen_bonds.length})</h3>
                    {selectedInteraction.hydrogen_bonds.map((hb, i) => (
                      <div key={i} className="text-slate-300">
                        {hb.residue} ({hb.receptor_atom}) ↔ {hb.ligand_atom} — {hb.distance_angstrom} Å
                      </div>
                    ))}
                    <h3 className="pt-2 font-semibold text-white">Hydrophobic Contacts ({selectedInteraction.hydrophobic_interactions.length})</h3>
                    {selectedInteraction.hydrophobic_interactions.slice(0, 10).map((hc, i) => (
                      <div key={i} className="text-slate-400">
                        {hc.residue} ({hc.receptor_atom}) — {hc.distance_angstrom} Å
                      </div>
                    ))}
                  </div>
                  <div className="rounded-xl border border-slate-800 bg-slate-900 p-4 space-y-2">
                    <h3 className="font-semibold text-white">Interacting Residues ({selectedInteraction.interacting_residues.length})</h3>
                    {selectedInteraction.interacting_residues.map((ir) => (
                      <div key={ir.residue} className="flex justify-between text-slate-300">
                        <span>{ir.residue} ({ir.interaction_types.join(', ')})</span>
                        <span>{ir.min_distance_angstrom} Å</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </section>
          )}

          {/* 13. Comparative Ligand Ranking */}
          {activeModule === 'ranking' && (
            <section className="space-y-4">
              <h2 className="text-lg font-bold">Comparative Ligand Ranking</h2>
              <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-200">
                Computational docking scores (kcal/mol) are AutoDock Vina estimates, not experimentally measured binding affinities. Ranked candidates are in silico hypotheses, not proven drugs.
              </div>
              <div className="overflow-x-auto rounded-xl border border-slate-800 bg-slate-900">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-slate-800 bg-slate-950 text-slate-400">
                    <tr>
                      <th className="p-3">Rank</th>
                      <th className="p-3">Ligand</th>
                      <th className="p-3">Vina Score (kcal/mol)</th>
                      <th className="p-3">H-Bonds</th>
                      <th className="p-3">Pocket Contacts</th>
                      <th className="p-3">Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rankedLigands.map((row, idx) => (
                      <tr key={row.result.id} className="border-b border-slate-800/60">
                        <td className="p-3 font-bold text-cyan-300">#{idx + 1}</td>
                        <td className="p-3 text-white">{row.ligand?.ligand_name || 'Ligand'}</td>
                        <td className="p-3 font-mono">{row.score.toFixed(2)}</td>
                        <td className="p-3">{row.hbonds}</td>
                        <td className="p-3">{row.contacts}</td>
                        <td className="p-3">
                          <button
                            onClick={() => handlePyMOLVisualise(row.result.id)}
                            className="rounded bg-cyan-600 px-2.5 py-1 text-white"
                          >
                            Visualise in PyMOL
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}

          {/* 14. Literature Research */}
          {activeModule === 'literature' && (
            <section className="space-y-4">
              <h2 className="text-lg font-bold">Literature Research (Europe PMC)</h2>
              <form onSubmit={handleLiteratureSearch} className="flex gap-2">
                <input
                  value={litQuery}
                  onChange={(e) => setLitQuery(e.target.value)}
                  placeholder="Search target protein, binding pocket, or inhibitor literature..."
                  className="flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm"
                />
                <button type="submit" className="rounded-lg bg-cyan-600 px-4 py-2 text-sm font-semibold">
                  Search & Save
                </button>
              </form>
              <div className="space-y-3">
                {overview?.literature.map((ref) => (
                  <div key={ref.id} className="rounded-xl border border-slate-800 bg-slate-900 p-4 text-xs space-y-1">
                    <div className="font-semibold text-white">{ref.title}</div>
                    <div className="text-slate-400">
                      {ref.authors.slice(0, 4).join(', ')} ({ref.publication_year || 'n.d.'})
                    </div>
                    {ref.source_url && (
                      <a href={ref.source_url} target="_blank" rel="noreferrer" className="text-cyan-400 underline">
                        {ref.source_url}
                      </a>
                    )}
                  </div>
                ))}
              </div>
            </section>
          )}

          {/* 15. Automated Research Reports */}
          {activeModule === 'reports' && (
            <section className="space-y-4">
              <h2 className="text-lg font-bold">Automated Research Reports</h2>
              <div className="flex gap-2">
                <input
                  value={reportTitle}
                  onChange={(e) => setReportTitle(e.target.value)}
                  className="flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm"
                />
                <button onClick={handleGenerateReport} className="rounded-lg bg-cyan-600 px-4 py-2 text-sm font-semibold">
                  Generate PDF Report
                </button>
              </div>
              <div className="space-y-2">
                {overview?.reports.map((rep) => (
                  <div key={rep.id} className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-900 p-3 text-xs">
                    <span className="font-medium text-white">{rep.report_title}</span>
                    {rep.signed_url && (
                      <a href={rep.signed_url} target="_blank" rel="noreferrer" className="rounded bg-cyan-600 px-3 py-1 text-white">
                        Download PDF
                      </a>
                    )}
                  </div>
                ))}
              </div>
            </section>
          )}

          {/* 16. Project History */}
          {activeModule === 'history' && (
            <section className="space-y-3">
              <h2 className="text-lg font-bold">Project History & Audit Trail</h2>
              {overview?.agent_executions.map((ex) => (
                <div key={ex.id} className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-900 p-3 text-xs">
                  <div>
                    <span className="font-semibold text-white">{ex.agent_name}</span> — {ex.task}
                  </div>
                  <span className="text-slate-400">{new Date(ex.created_at).toLocaleString()}</span>
                </div>
              ))}
            </section>
          )}

          {/* 17. Settings */}
          {activeModule === 'settings' && (
            <section className="rounded-xl border border-slate-800 bg-slate-900 p-6 space-y-3 text-xs">
              <h2 className="text-lg font-bold text-white">System & Integration Diagnostics</h2>
              <div className="grid gap-2 sm:grid-cols-2">
                <div className="rounded border border-slate-800 bg-slate-950 p-3">
                  Frontend Supabase Configured: <strong>{String(isSupabaseFrontendConfigured)}</strong>
                </div>
                <div className="rounded border border-slate-800 bg-slate-950 p-3">
                  Backend Supabase Configured: <strong>{String(health?.supabase_configured ?? false)}</strong>
                </div>
                <div className="rounded border border-slate-800 bg-slate-950 p-3">
                  AutoDock Vina Binary: <strong>{String(health?.vina_available ?? false)}</strong>
                </div>
                <div className="rounded border border-slate-800 bg-slate-950 p-3">
                  PyMOL Executable / MCP: <strong>{`${health?.pymol_available ?? false} / ${health?.pymol_mcp_script_exists ?? false}`}</strong>
                </div>
              </div>
            </section>
          )}
        </div>
      </main>
    </div>
  )
}

function StatCard({ label, value }: { label: string; value: number | string }) {
  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900 p-4">
      <div className="text-xs text-slate-400">{label}</div>
      <div className="mt-1 text-2xl font-bold text-white">{value}</div>
    </div>
  )
}
