import React, { useState } from 'react'
import { Atom, CheckSquare, Cpu, Play, RefreshCw, ShieldAlert } from 'lucide-react'
import { apiFetch } from '../../lib/api'
import type { ProjectOverview } from '../../types'

interface Props {
  mode: 'docking' | 'agent_monitor'
  selectedProjectId: string | null
  overview: ProjectOverview | null
  onRefresh: () => Promise<void>
  onSuccess: (msg: string) => void
  onError: (msg: string) => void
  onSelectResult: (resultId: string) => void
}

interface RedockResult {
  resname: string
  best_docking_score: number
  rmsd: { rmsd_angstrom: number | null; within_2A_threshold?: boolean; note?: string } | null
  interaction_comparison: {
    native_residue_count: number
    redocked_residue_count: number
    shared_residues: string[]
    residue_jaccard_similarity: number
  }
  software_version: string
  random_seed: number
}

export const DockingWorkspaceView: React.FC<Props> = ({
  mode,
  selectedProjectId,
  overview,
  onRefresh,
  onSuccess,
  onError,
  onSelectResult,
}) => {
  const [proteinId, setProteinId] = useState('')
  const [siteId, setSiteId] = useState('')
  const [selectedLigands, setSelectedLigands] = useState<string[]>([])
  const [exhaustiveness, setExhaustiveness] = useState(8)
  const [numModes, setNumModes] = useState(9)
  const [seed, setSeed] = useState(42)
  const [redockResname, setRedockResname] = useState('')
  const [redockOutput, setRedockOutput] = useState<RedockResult | null>(null)
  const [busy, setBusy] = useState(false)

  const proteins = overview?.proteins ?? []
  const sites = overview?.binding_sites ?? []
  const ligands = overview?.ligands ?? []
  const activeProtId = proteinId || proteins[0]?.id || ''
  const activeSiteId = siteId || sites.find((s) => s.confirmation_status === 'confirmed')?.id || sites[0]?.id || ''

  const latestAnalysis = overview?.analyses.find((a) => a.protein_id === activeProtId)
  const cocrystalList = ((latestAnalysis?.structural_observations as Record<string, any>)?.cocrystallized_ligands ??
    []) as Array<{ resname: string; chain: string; resseq: number }>

  function toggleLigand(id: string) {
    setSelectedLigands((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]))
  }

  async function handleLaunchBatch(e: React.FormEvent) {
    e.preventDefault()
    if (!selectedProjectId || !activeProtId || !activeSiteId) return
    const ligIds = selectedLigands.length > 0 ? selectedLigands : ligands[0] ? [ligands[0].id] : []
    if (ligIds.length === 0) return
    setBusy(true)
    try {
      if (ligIds.length === 1) {
        await apiFetch(`/api/projects/${selectedProjectId}/docking-jobs`, {
          method: 'POST',
          body: JSON.stringify({
            protein_id: activeProtId,
            ligand_id: ligIds[0],
            binding_site_id: activeSiteId,
            exhaustiveness,
            num_modes: numModes,
            random_seed: seed,
          }),
        })
      } else {
        await apiFetch(`/api/projects/${selectedProjectId}/docking-jobs/batch`, {
          method: 'POST',
          body: JSON.stringify({
            protein_id: activeProtId,
            ligand_ids: ligIds,
            binding_site_id: activeSiteId,
            exhaustiveness,
            num_modes: numModes,
            random_seed: seed,
          }),
        })
      }
      await onRefresh()
      onSuccess(`Queued ${ligIds.length} AutoDock Vina job(s). Realtime updates active.`)
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Docking submission failed')
    } finally {
      setBusy(false)
    }
  }

  async function handleRedockValidation() {
    const resname = redockResname || cocrystalList[0]?.resname
    if (!selectedProjectId || !activeProtId || !activeSiteId || !resname) return
    setBusy(true)
    try {
      const res = await apiFetch<RedockResult>(`/api/projects/${selectedProjectId}/docking-jobs/redock`, {
        method: 'POST',
        body: JSON.stringify({
          protein_id: activeProtId,
          binding_site_id: activeSiteId,
          resname,
          exhaustiveness,
          num_modes: numModes,
          random_seed: seed,
        }),
      })
      setRedockOutput(res)
      await onRefresh()
      onSuccess(`Co-crystallised redocking validation complete for ${resname}.`)
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Redocking validation failed')
    } finally {
      setBusy(false)
    }
  }

  if (mode === 'agent_monitor') {
    const executions = overview?.agent_executions ?? []
    return (
      <section className="space-y-4">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Cpu className="h-5 w-5 text-cyan-400" />
            <h2 className="text-lg font-bold text-white">Agent Orchestration Monitor (Supabase Realtime)</h2>
          </div>
          <button
            onClick={onRefresh}
            className="flex items-center gap-1.5 rounded-lg border border-slate-700 px-3 py-1.5 text-xs text-slate-300 hover:bg-slate-800"
          >
            <RefreshCw className="h-3.5 w-3.5" /> Refresh
          </button>
        </div>
        <div className="space-y-2">
          {executions.map((ex) => (
            <div key={ex.id} className="rounded-xl border border-slate-800 bg-slate-900 p-3.5 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <span className="font-semibold text-white">{ex.agent_name}</span>
                  <span className="mx-2 text-slate-500">•</span>
                  <span className="text-slate-300">{ex.task}</span>
                </div>
                <span
                  className={`rounded px-2 py-0.5 text-[11px] font-medium ${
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
              {ex.error_message && <p className="mt-1.5 text-rose-300">{ex.error_message}</p>}
              {Object.keys(ex.output_metadata || {}).length > 0 && (
                <pre className="mt-2 overflow-x-auto rounded bg-slate-950 p-2 text-[10px] text-slate-400">
                  {JSON.stringify(ex.output_metadata, null, 2)}
                </pre>
              )}
            </div>
          ))}
        </div>
      </section>
    )
  }

  return (
    <section className="space-y-5">
      <div className="flex items-center gap-2">
        <Atom className="h-5 w-5 text-cyan-400" />
        <h2 className="text-lg font-bold text-white">Molecular Docking Workspace (AutoDock Vina)</h2>
      </div>

      <form onSubmit={handleLaunchBatch} className="rounded-xl border border-slate-800 bg-slate-900 p-5 space-y-4 text-xs">
        <div className="grid gap-3 md:grid-cols-2">
          <label>
            <span className="text-slate-400">Target Protein Receptor</span>
            <select
              value={activeProtId}
              onChange={(e) => setProteinId(e.target.value)}
              className="mt-1 w-full rounded border border-slate-700 bg-slate-950 p-2 text-white"
            >
              {proteins.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.protein_name} (v{p.structure_version}, {p.validation_status})
                </option>
              ))}
            </select>
          </label>
          <label>
            <span className="text-slate-400">Confirmed Binding Site</span>
            <select
              value={activeSiteId}
              onChange={(e) => setSiteId(e.target.value)}
              className="mt-1 w-full rounded border border-slate-700 bg-slate-950 p-2 text-white"
            >
              {sites.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.identification_method} — {s.confirmation_status}
                </option>
              ))}
            </select>
          </label>
        </div>

        <div>
          <div className="mb-2 flex items-center justify-between">
            <span className="font-semibold text-slate-300">Select Prepared Ligands for Batch Screening</span>
            <button
              type="button"
              onClick={() => setSelectedLigands(ligands.map((l) => l.id))}
              className="flex items-center gap-1 text-cyan-400 hover:underline"
            >
              <CheckSquare className="h-3.5 w-3.5" /> Select All ({ligands.length})
            </button>
          </div>
          <div className="grid max-h-40 gap-2 overflow-y-auto sm:grid-cols-2 lg:grid-cols-3">
            {ligands.map((l) => {
              const checked = selectedLigands.includes(l.id)
              return (
                <label
                  key={l.id}
                  className={`flex cursor-pointer items-center gap-2 rounded-lg border p-2 ${
                    checked ? 'border-cyan-500 bg-cyan-500/10' : 'border-slate-800 bg-slate-950'
                  }`}
                >
                  <input type="checkbox" checked={checked} onChange={() => toggleLigand(l.id)} />
                  <span className="truncate text-white">{l.ligand_name}</span>
                </label>
              )
            })}
          </div>
        </div>

        <div className="grid gap-3 sm:grid-cols-3">
          <label>
            <span className="text-slate-400">Exhaustiveness</span>
            <input type="number" min={1} max={32} value={exhaustiveness} onChange={(e) => setExhaustiveness(Number(e.target.value))} className="mt-1 w-full rounded border border-slate-700 bg-slate-950 p-2 text-white" />
          </label>
          <label>
            <span className="text-slate-400">Num Modes</span>
            <input type="number" min={1} max={20} value={numModes} onChange={(e) => setNumModes(Number(e.target.value))} className="mt-1 w-full rounded border border-slate-700 bg-slate-950 p-2 text-white" />
          </label>
          <label>
            <span className="text-slate-400">Random Seed</span>
            <input type="number" value={seed} onChange={(e) => setSeed(Number(e.target.value))} className="mt-1 w-full rounded border border-slate-700 bg-slate-950 p-2 text-white" />
          </label>
        </div>

        <button
          type="submit"
          disabled={busy || !activeProtId || !activeSiteId || ligands.length === 0}
          className="flex items-center gap-2 rounded-lg bg-cyan-600 px-4 py-2.5 font-semibold text-white hover:bg-cyan-500 disabled:opacity-50"
        >
          <Play className="h-4 w-4" />
          Launch AutoDock Vina Screening ({selectedLigands.length || (ligands.length ? 1 : 0)} Ligand(s))
        </button>
      </form>

      {/* Co-crystallized Redocking Reproducibility Validation */}
      {cocrystalList.length > 0 && (
        <div className="rounded-xl border border-slate-800 bg-slate-900 p-4 text-xs space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="font-semibold text-white">Reproducibility Validation: Co-Crystallised Ligand Redocking</h3>
              <p className="text-slate-400">Re-dock native crystal ligand into confirmed pocket and verify heavy-atom RMSD ≤ 2.0 Å.</p>
            </div>
            <div className="flex items-center gap-2">
              <select
                value={redockResname || cocrystalList[0].resname}
                onChange={(e) => setRedockResname(e.target.value)}
                className="rounded border border-slate-700 bg-slate-950 px-2 py-1.5"
              >
                {cocrystalList.map((c) => (
                  <option key={`${c.chain}-${c.resseq}`} value={c.resname}>
                    {c.resname} (Chain {c.chain}:{c.resseq})
                  </option>
                ))}
              </select>
              <button
                type="button"
                onClick={handleRedockValidation}
                disabled={busy}
                className="rounded-lg border border-cyan-500/60 px-3 py-1.5 font-semibold text-cyan-300 hover:bg-cyan-500/10"
              >
                Run Redocking Check
              </button>
            </div>
          </div>

          {redockOutput && (
            <div className="rounded-lg border border-slate-800 bg-slate-950 p-3 space-y-1">
              <div className="font-semibold text-white">
                Redocked {redockOutput.resname}: Score {redockOutput.best_docking_score.toFixed(2)} kcal/mol • Heavy-Atom RMSD:{' '}
                {redockOutput.rmsd?.rmsd_angstrom ?? 'N/A'} Å{' '}
                {redockOutput.rmsd?.within_2A_threshold !== undefined && (
                  <span className={redockOutput.rmsd.within_2A_threshold ? 'text-emerald-400' : 'text-amber-400'}>
                    ({redockOutput.rmsd.within_2A_threshold ? 'PASS ≤ 2.0 Å' : 'ABOVE 2.0 Å'})
                  </span>
                )}
              </div>
              <div className="text-slate-400">
                Interaction Jaccard Overlap: {(redockOutput.interaction_comparison.residue_jaccard_similarity * 100).toFixed(0)}% (Shared:{' '}
                {redockOutput.interaction_comparison.shared_residues.join(', ') || 'None'})
              </div>
            </div>
          )}
        </div>
      )}

      {/* Docking Jobs & Pose Table */}
      <div className="space-y-3">
        {(overview?.docking_jobs ?? []).map((job) => {
          const jobResults = (overview?.docking_results ?? []).filter((r) => r.docking_job_id === job.id)
          const lig = ligands.find((l) => l.id === job.ligand_id)
          return (
            <div key={job.id} className="rounded-xl border border-slate-800 bg-slate-900 p-4 text-xs space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <span className="font-semibold text-white">{lig?.ligand_name || job.ligand_id}</span>
                  <span className="ml-2 text-slate-400">
                    {job.software_version || 'AutoDock Vina'} • Seed {job.random_seed ?? 42}
                  </span>
                </div>
                <span className="rounded bg-slate-800 px-2.5 py-0.5 text-cyan-300">{job.execution_status}</span>
              </div>

              {jobResults.length > 0 && (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-[11px]">
                    <thead className="text-slate-400">
                      <tr>
                        <th className="py-1">Pose</th>
                        <th>Vina Score (kcal/mol)</th>
                        <th>RMSD l.b. / u.b.</th>
                        <th>Action</th>
                      </tr>
                    </thead>
                    <tbody>
                      {jobResults.map((r) => (
                        <tr key={r.id} className="border-t border-slate-800">
                          <td className="py-1.5">Pose #{r.pose_number}</td>
                          <td className="font-mono text-emerald-300">{r.docking_score.toFixed(2)}</td>
                          <td>
                            {String(r.rmsd_information?.vina_rmsd_lb ?? 0)} / {String(r.rmsd_information?.vina_rmsd_ub ?? 0)}
                          </td>
                          <td>
                            <button
                              onClick={() => onSelectResult(r.id)}
                              className="text-cyan-400 hover:underline"
                            >
                              Inspect Interactions & 3D Pose
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}

              {job.execution_status === 'failed' && job.execution_logs && (
                <div className="flex items-start gap-2 rounded bg-rose-500/10 p-2 text-rose-200">
                  <ShieldAlert className="h-4 w-4 shrink-0" />
                  <pre className="whitespace-pre-wrap">{job.execution_logs}</pre>
                </div>
              )}
            </div>
          )
        })}
      </div>
    </section>
  )
}
