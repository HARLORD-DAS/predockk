import React, { useState } from 'react'
import { CheckCircle2, Circle, FolderPlus, Trash2 } from 'lucide-react'
import type { ProjectOverview, ResearchProject } from '../../types'

interface Props {
  mode: 'dashboard' | 'new_project'
  projects: ResearchProject[]
  selectedProjectId: string | null
  overview: ProjectOverview | null
  onSelectProject: (id: string) => void
  onCreateProject: (data: { project_name: string; target_disease: string; description: string }) => Promise<void>
  onDeleteProject: (id: string) => Promise<void>
  onNavigate: (tab: any) => void
}

export const DashboardView: React.FC<Props> = ({
  mode,
  projects,
  selectedProjectId,
  overview,
  onSelectProject,
  onCreateProject,
  onDeleteProject,
  onNavigate,
}) => {
  const [name, setName] = useState('')
  const [disease, setDisease] = useState('')
  const [desc, setDesc] = useState('')

  if (mode === 'new_project') {
    return (
      <section className="max-w-xl rounded-xl border border-slate-800 bg-slate-900 p-6">
        <div className="mb-4 flex items-center gap-2">
          <FolderPlus className="h-5 w-5 text-cyan-400" />
          <h2 className="text-lg font-bold text-white">New Research Project</h2>
        </div>
        <form
          onSubmit={async (e) => {
            e.preventDefault()
            await onCreateProject({ project_name: name, target_disease: disease, description: desc })
            setName('')
            setDisease('')
            setDesc('')
          }}
          className="space-y-4"
        >
          <div>
            <label className="mb-1 block text-xs text-slate-400">Project Name *</label>
            <input
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g., EGFR Kinase Inhibitor Screening"
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs text-slate-400">Target Disease / Therapeutic Area</label>
            <input
              value={disease}
              onChange={(e) => setDisease(e.target.value)}
              placeholder="e.g., Non-small cell lung cancer"
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs text-slate-400">Scientific Objective & Notes</label>
            <textarea
              rows={4}
              value={desc}
              onChange={(e) => setDesc(e.target.value)}
              placeholder="Describe receptor target, screening hypothesis, and selectivity goals..."
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
            />
          </div>
          <button type="submit" className="rounded-lg bg-cyan-600 px-4 py-2 text-sm font-semibold text-white hover:bg-cyan-500">
            Create Research Project
          </button>
        </form>
      </section>
    )
  }

  const hasProtein = (overview?.proteins.length ?? 0) > 0
  const hasValidated = overview?.proteins.some((p) => p.validation_status.startsWith('validated')) ?? false
  const hasConfirmedSite = overview?.binding_sites.some((s) => s.confirmation_status === 'confirmed') ?? false
  const hasLigands = (overview?.ligands.length ?? 0) > 0
  const hasCompletedDocking = overview?.docking_jobs.some((j) => j.execution_status === 'completed') ?? false
  const hasInteractions = (overview?.interactions.length ?? 0) > 0
  const hasReports = (overview?.reports.length ?? 0) > 0

  const stages = [
    { label: '1. Protein Uploaded', done: hasProtein, target: 'protein_upload' },
    { label: '2. Structure Validated', done: hasValidated, target: 'protein_validation' },
    { label: '3. Pocket Confirmed', done: hasConfirmedSite, target: 'binding_site' },
    { label: '4. Ligands Prepared', done: hasLigands, target: 'ligand_library' },
    { label: '5. Vina Docked', done: hasCompletedDocking, target: 'docking' },
    { label: '6. Interactions Profiled', done: hasInteractions, target: 'interactions' },
    { label: '7. Report Exported', done: hasReports, target: 'reports' },
  ]

  return (
    <section className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-xl font-bold text-white">Research Project Dashboard</h2>
          <p className="text-xs text-slate-400">End-to-end structure-based screening workflow backed by Supabase</p>
        </div>
        <button
          onClick={() => onNavigate('new_project')}
          className="rounded-lg bg-cyan-600 px-3 py-2 text-xs font-semibold text-white hover:bg-cyan-500"
        >
          + New Research Project
        </button>
      </div>

      {/* Pipeline Stepper */}
      {overview && (
        <div className="rounded-xl border border-slate-800 bg-slate-900 p-4">
          <div className="mb-3 text-xs font-semibold text-slate-300">
            Active Pipeline: <span className="text-cyan-300">{overview.project.project_name}</span>
          </div>
          <div className="grid gap-2 sm:grid-cols-4 lg:grid-cols-7">
            {stages.map((st) => (
              <button
                key={st.label}
                onClick={() => onNavigate(st.target)}
                className={`flex items-center gap-1.5 rounded-lg border px-2.5 py-2 text-left text-[11px] transition ${
                  st.done
                    ? 'border-emerald-500/40 bg-emerald-500/10 text-emerald-200'
                    : 'border-slate-800 bg-slate-950 text-slate-400 hover:border-slate-700'
                }`}
              >
                {st.done ? <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-emerald-400" /> : <Circle className="h-3.5 w-3.5 shrink-0" />}
                <span>{st.label}</span>
              </button>
            ))}
          </div>
        </div>
      )}

      {/* KPI Metrics */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
        <Kpi title="Proteins" value={overview?.proteins.length ?? 0} />
        <Kpi title="Confirmed Pockets" value={overview?.binding_sites.filter((s) => s.confirmation_status === 'confirmed').length ?? 0} />
        <Kpi title="Prepared Ligands" value={overview?.ligands.length ?? 0} />
        <Kpi title="Completed Dockings" value={overview?.docking_jobs.filter((j) => j.execution_status === 'completed').length ?? 0} />
        <Kpi title="PyMOL Renders" value={overview?.visualisations.length ?? 0} />
      </div>

      {/* Project Cards */}
      <div className="grid gap-3 md:grid-cols-2">
        {projects.map((p) => (
          <div
            key={p.id}
            onClick={() => onSelectProject(p.id)}
            className={`cursor-pointer rounded-xl border p-4 transition ${
              p.id === selectedProjectId ? 'border-cyan-500 bg-slate-900' : 'border-slate-800 bg-slate-900/50 hover:border-slate-700'
            }`}
          >
            <div className="flex items-start justify-between gap-2">
              <div>
                <h3 className="font-semibold text-white">{p.project_name}</h3>
                <p className="mt-0.5 text-xs text-cyan-300">{p.target_disease || 'General Target Screening'}</p>
              </div>
              <div className="flex items-center gap-2">
                <span className="rounded bg-slate-800 px-2 py-0.5 text-[11px] text-slate-300">{p.status}</span>
                <button
                  title="Delete project"
                  onClick={(e) => {
                    e.stopPropagation()
                    onDeleteProject(p.id)
                  }}
                  className="rounded p-1 text-slate-500 hover:bg-rose-500/10 hover:text-rose-400"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
            <p className="mt-2 text-xs text-slate-400">{p.description || 'No description provided.'}</p>
            <p className="mt-2 text-[11px] text-slate-500">Created {new Date(p.created_at).toLocaleString()}</p>
          </div>
        ))}
        {projects.length === 0 && (
          <div className="col-span-2 rounded-xl border border-dashed border-slate-800 p-8 text-center text-xs text-slate-400">
            No research projects yet. Create a project to upload your target protein structure.
          </div>
        )}
      </div>
    </section>
  )
}

function Kpi({ title, value }: { title: string; value: number }) {
  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900 p-4">
      <div className="text-xs text-slate-400">{title}</div>
      <div className="mt-1 text-2xl font-bold text-white">{value}</div>
    </div>
  )
}
