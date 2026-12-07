import React, { useMemo, useState } from 'react'
import { BookOpen, FileText, History, Settings as SettingsIcon, Trophy } from 'lucide-react'
import { apiFetch } from '../../lib/api'
import { isSupabaseFrontendConfigured } from '../../lib/supabase'
import type { DockingResult, ProjectOverview } from '../../types'

export interface HealthStatus {
  status: string
  supabase_configured: boolean
  vina_available: boolean
  pymol_available: boolean
  pymol_mcp_script_exists: boolean
}

interface Props {
  mode: 'ranking' | 'literature' | 'reports' | 'history' | 'settings'
  selectedProjectId: string | null
  overview: ProjectOverview | null
  health: HealthStatus | null
  onRefresh: () => Promise<void>
  onSuccess: (msg: string) => void
  onError: (msg: string) => void
  onSelectResultAndOpenInteractions: (resultId: string) => void
}

export const RankingLiteratureReportsView: React.FC<Props> = ({
  mode,
  selectedProjectId,
  overview,
  health,
  onRefresh,
  onSuccess,
  onError,
  onSelectResultAndOpenInteractions,
}) => {
  const [litQuery, setLitQuery] = useState('')
  const [reportTitle, setReportTitle] = useState('PreDock AI Computational Screening Report')
  const [busy, setBusy] = useState(false)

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

  async function handleLiteratureSearch(e: React.FormEvent) {
    e.preventDefault()
    if (!selectedProjectId || !litQuery.trim()) return
    setBusy(true)
    try {
      await apiFetch(`/api/projects/${selectedProjectId}/literature/search`, {
        method: 'POST',
        body: JSON.stringify({ query: litQuery.trim(), limit: 8 }),
      })
      await onRefresh()
      onSuccess('Literature references retrieved from Europe PMC and stored in Supabase.')
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Literature search failed')
    } finally {
      setBusy(false)
    }
  }

  async function handleGenerateReport() {
    if (!selectedProjectId) return
    setBusy(true)
    try {
      await apiFetch(`/api/projects/${selectedProjectId}/reports`, {
        method: 'POST',
        body: JSON.stringify({ report_title: reportTitle }),
      })
      await onRefresh()
      onSuccess('PDF research report generated and uploaded to Supabase Storage.')
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Report generation failed')
    } finally {
      setBusy(false)
    }
  }

  if (mode === 'ranking') {
    const maxAbs = Math.max(...rankedLigands.map((r) => Math.abs(r.score)), 1)
    return (
      <section className="space-y-4">
        <div className="flex items-center gap-2">
          <Trophy className="h-5 w-5 text-cyan-400" />
          <h2 className="text-lg font-bold text-white">Comparative Ligand Ranking</h2>
        </div>
        <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-200">
          Scientific Notice: AutoDock Vina scores (kcal/mol) are computational docking estimates, not experimentally measured binding affinities (Kd/Ki/IC50). Ranked candidates are in silico hypotheses and must not be described as proven drugs.
        </div>

        {rankedLigands.length > 0 && (
          <div className="rounded-xl border border-slate-800 bg-slate-900 p-4 space-y-2">
            {rankedLigands.map((r, i) => (
              <div key={r.result.id} className="space-y-1 text-xs">
                <div className="flex justify-between">
                  <span className="font-medium text-white">
                    #{i + 1} {r.ligand?.ligand_name}
                  </span>
                  <span className="font-mono text-cyan-300">{r.score.toFixed(2)} kcal/mol</span>
                </div>
                <div className="h-2 overflow-hidden rounded-full bg-slate-800">
                  <div
                    className="h-full bg-gradient-to-r from-cyan-500 to-emerald-400"
                    style={{ width: `${Math.min(100, (Math.abs(r.score) / maxAbs) * 100)}%` }}
                  />
                </div>
              </div>
            ))}
          </div>
        )}

        <div className="overflow-x-auto rounded-xl border border-slate-800 bg-slate-900">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-800 bg-slate-950 text-slate-400">
              <tr>
                <th className="p-3">Rank</th>
                <th className="p-3">Ligand</th>
                <th className="p-3">MW</th>
                <th className="p-3">QED</th>
                <th className="p-3">Vina Score (kcal/mol)</th>
                <th className="p-3">H-Bonds</th>
                <th className="p-3">Contacts</th>
                <th className="p-3">Inspect</th>
              </tr>
            </thead>
            <tbody>
              {rankedLigands.map((row, idx) => (
                <tr key={row.result.id} className="border-b border-slate-800/60">
                  <td className="p-3 font-bold text-cyan-300">#{idx + 1}</td>
                  <td className="p-3 font-medium text-white">{row.ligand?.ligand_name}</td>
                  <td className="p-3">{row.ligand?.molecular_weight ?? '-'}</td>
                  <td className="p-3">{String(row.ligand?.descriptors?.qed ?? '-')}</td>
                  <td className="p-3 font-mono text-emerald-300">{row.score.toFixed(2)}</td>
                  <td className="p-3">{row.hbonds}</td>
                  <td className="p-3">{row.contacts}</td>
                  <td className="p-3">
                    <button
                      onClick={() => onSelectResultAndOpenInteractions(row.result.id)}
                      className="rounded bg-cyan-600 px-2.5 py-1 text-white"
                    >
                      3D & Interactions
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    )
  }

  if (mode === 'literature') {
    return (
      <section className="space-y-4">
        <div className="flex items-center gap-2">
          <BookOpen className="h-5 w-5 text-cyan-400" />
          <h2 className="text-lg font-bold text-white">Literature Research (Europe PMC)</h2>
        </div>
        <form onSubmit={handleLiteratureSearch} className="flex gap-2">
          <input
            value={litQuery}
            onChange={(e) => setLitQuery(e.target.value)}
            placeholder="Search target protein, active site residues, or inhibitor series..."
            className="flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
          />
          <button type="submit" disabled={busy} className="rounded-lg bg-cyan-600 px-4 py-2 text-sm font-semibold text-white">
            Search & Store
          </button>
        </form>
        <div className="space-y-3">
          {(overview?.literature ?? []).map((ref) => (
            <div key={ref.id} className="rounded-xl border border-slate-800 bg-slate-900 p-4 text-xs space-y-1.5">
              <div className="font-semibold text-white">{ref.title}</div>
              <div className="text-slate-400">
                {ref.authors.slice(0, 5).join(', ')} ({ref.publication_year || 'n.d.'})
              </div>
              {ref.abstract && <p className="line-clamp-3 text-slate-300">{ref.abstract}</p>}
              {ref.source_url && (
                <a href={ref.source_url} target="_blank" rel="noreferrer" className="inline-block text-cyan-400 underline">
                  {ref.source_url}
                </a>
              )}
            </div>
          ))}
        </div>
      </section>
    )
  }

  if (mode === 'reports') {
    return (
      <section className="space-y-4">
        <div className="flex items-center gap-2">
          <FileText className="h-5 w-5 text-cyan-400" />
          <h2 className="text-lg font-bold text-white">Automated Research Reports</h2>
        </div>
        <div className="flex gap-2">
          <input
            value={reportTitle}
            onChange={(e) => setReportTitle(e.target.value)}
            className="flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
          />
          <button
            onClick={handleGenerateReport}
            disabled={busy || !selectedProjectId}
            className="rounded-lg bg-cyan-600 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50"
          >
            Generate PDF Report
          </button>
        </div>
        <div className="space-y-2">
          {(overview?.reports ?? []).map((rep) => (
            <div key={rep.id} className="flex items-center justify-between rounded-xl border border-slate-800 bg-slate-900 p-4 text-xs">
              <div>
                <div className="font-semibold text-white">{rep.report_title}</div>
                <div className="text-slate-400">{new Date(rep.created_at).toLocaleString()}</div>
              </div>
              {rep.signed_url && (
                <a href={rep.signed_url} target="_blank" rel="noreferrer" className="rounded-lg bg-cyan-600 px-3 py-1.5 font-medium text-white">
                  Download PDF
                </a>
              )}
            </div>
          ))}
        </div>
      </section>
    )
  }

  if (mode === 'history') {
    return (
      <section className="space-y-3">
        <div className="flex items-center gap-2">
          <History className="h-5 w-5 text-cyan-400" />
          <h2 className="text-lg font-bold text-white">Project History & Scientific Audit Trail</h2>
        </div>
        {(overview?.agent_executions ?? []).map((ex) => (
          <div key={ex.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-800 bg-slate-900 p-3 text-xs">
            <div>
              <span className="font-semibold text-white">{ex.agent_name}</span> — {ex.task}{' '}
              <span className="ml-2 text-cyan-300">[{ex.execution_status}]</span>
            </div>
            <span className="text-slate-400">{new Date(ex.created_at).toLocaleString()}</span>
          </div>
        ))}
      </section>
    )
  }

  return (
    <section className="rounded-xl border border-slate-800 bg-slate-900 p-6 space-y-4 text-xs">
      <div className="flex items-center gap-2">
        <SettingsIcon className="h-5 w-5 text-cyan-400" />
        <h2 className="text-lg font-bold text-white">System & Integration Settings</h2>
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="rounded-lg border border-slate-800 bg-slate-950 p-3">
          Frontend Supabase Env: <strong>{isSupabaseFrontendConfigured ? 'Configured' : 'Missing'}</strong>
        </div>
        <div className="rounded-lg border border-slate-800 bg-slate-950 p-3">
          Backend Supabase Env: <strong>{health?.supabase_configured ? 'Configured' : 'Missing'}</strong>
        </div>
        <div className="rounded-lg border border-slate-800 bg-slate-950 p-3">
          AutoDock Vina Binary: <strong>{health?.vina_available ? 'Available' : 'Not Found'}</strong>
        </div>
        <div className="rounded-lg border border-slate-800 bg-slate-950 p-3">
          PyMOL / PyMOL MCP Script: <strong>{`${health?.pymol_available ?? false} / ${health?.pymol_mcp_script_exists ?? false}`}</strong>
        </div>
      </div>
    </section>
  )
}
