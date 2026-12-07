import React, { useEffect, useState } from 'react'
import { Activity, Download, Eye } from 'lucide-react'
import { apiFetch, apiFetchText } from '../../lib/api'
import type { ProjectOverview } from '../../types'
import { Viewer3D } from '../Viewer3D'

interface Props {
  mode: 'pymol_vis' | 'interactions'
  selectedProjectId: string | null
  overview: ProjectOverview | null
  selectedResultId: string | null
  onSelectResultId: (id: string) => void
  onRefresh: () => Promise<void>
  onSuccess: (msg: string) => void
  onError: (msg: string) => void
}

export const InteractionsAndPyMOLView: React.FC<Props> = ({
  mode,
  selectedProjectId,
  overview,
  selectedResultId,
  onSelectResultId,
  onRefresh,
  onSuccess,
  onError,
}) => {
  const [receptorPdb, setReceptorPdb] = useState<string | null>(null)
  const [posePdb, setPosePdb] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const protein = overview?.proteins[0] ?? null
  const results = overview?.docking_results ?? []
  const activeResult = results.find((r) => r.id === selectedResultId) ?? results[0] ?? null
  const activeInteraction = overview?.interactions.find((i) => i.docking_result_id === activeResult?.id) ?? null
  const activeSite = overview?.binding_sites.find((s) => s.confirmation_status === 'confirmed') ?? overview?.binding_sites[0] ?? null

  useEffect(() => {
    if (!protein) return
    apiFetchText(`/api/proteins/${protein.id}/structure?variant=processed`)
      .then(setReceptorPdb)
      .catch(() => setReceptorPdb(null))
  }, [protein?.id])

  useEffect(() => {
    if (!activeResult) {
      setPosePdb(null)
      return
    }
    apiFetchText(`/api/docking-results/${activeResult.id}/pose`)
      .then(setPosePdb)
      .catch(() => setPosePdb(null))
  }, [activeResult?.id])

  async function handleRenderPyMOL() {
    if (!selectedProjectId || !protein) return
    setBusy(true)
    try {
      await apiFetch(`/api/projects/${selectedProjectId}/visualise`, {
        method: 'POST',
        body: JSON.stringify({
          protein_id: protein.id,
          docking_result_id: activeResult?.id ?? null,
          binding_site_id: activeSite?.id ?? null,
        }),
      })
      await onRefresh()
      onSuccess('PyMOL molecular visualisation rendered and saved to Supabase Storage.')
    } catch (err) {
      onError(err instanceof Error ? err.message : 'PyMOL visualisation failed')
    } finally {
      setBusy(false)
    }
  }

  const highlightResNums = activeInteraction?.interacting_residues.slice(0, 12).map((r) => r.resseq) ?? []

  if (mode === 'pymol_vis') {
    const visualisations = overview?.visualisations ?? []
    return (
      <section className="space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Eye className="h-5 w-5 text-cyan-400" />
            <h2 className="text-lg font-bold text-white">PyMOL Visualisation Workspace</h2>
          </div>
          <div className="flex items-center gap-2">
            {results.length > 0 && (
              <select
                value={activeResult?.id || ''}
                onChange={(e) => onSelectResultId(e.target.value)}
                className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white"
              >
                {results.map((r) => (
                  <option key={r.id} value={r.id}>
                    Pose #{r.pose_number} ({r.docking_score} kcal/mol)
                  </option>
                ))}
              </select>
            )}
            <button
              onClick={handleRenderPyMOL}
              disabled={!protein || busy}
              className="rounded-lg bg-cyan-600 px-3 py-2 text-xs font-semibold text-white hover:bg-cyan-500 disabled:opacity-50"
            >
              {busy ? 'Rendering with PyMOL...' : 'Generate PyMOL Render (.png + .pse)'}
            </button>
          </div>
        </div>

        <Viewer3D
          receptorPdb={receptorPdb}
          posePdb={posePdb}
          bindingSite={activeSite}
          highlightResidues={highlightResNums}
          heightClass="h-96"
        />

        <div className="grid gap-4 md:grid-cols-2">
          {visualisations.map((v) => (
            <div key={v.id} className="rounded-xl border border-slate-800 bg-slate-900 p-4 space-y-2 text-xs">
              {v.image_signed_url ? (
                <img src={v.image_signed_url} alt="PyMOL complex render" className="w-full rounded-lg border border-slate-800" />
              ) : (
                <div className="rounded bg-slate-950 p-6 text-center text-slate-400">Image unavailable</div>
              )}
              <div className="flex items-center justify-between text-slate-400">
                <span>Engine: {String(v.visualisation_metadata?.mode ?? 'pymol')}</span>
                {v.session_signed_url && (
                  <a
                    href={v.session_signed_url}
                    target="_blank"
                    rel="noreferrer"
                    className="flex items-center gap-1 text-cyan-400 hover:underline"
                  >
                    <Download className="h-3.5 w-3.5" /> Download .pse
                  </a>
                )}
              </div>
            </div>
          ))}
        </div>
      </section>
    )
  }

  return (
    <section className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Activity className="h-5 w-5 text-cyan-400" />
          <h2 className="text-lg font-bold text-white">Protein–Ligand Interaction Viewer</h2>
        </div>
        {results.length > 0 && (
          <select
            value={activeResult?.id || ''}
            onChange={(e) => onSelectResultId(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white"
          >
            {results.map((r) => (
              <option key={r.id} value={r.id}>
                Pose #{r.pose_number} — {r.docking_score.toFixed(2)} kcal/mol
              </option>
            ))}
          </select>
        )}
      </div>

      <Viewer3D
        receptorPdb={receptorPdb}
        posePdb={posePdb}
        bindingSite={activeSite}
        highlightResidues={highlightResNums}
        heightClass="h-80"
      />

      {!activeInteraction ? (
        <div className="rounded-xl border border-slate-800 bg-slate-900 p-6 text-center text-xs text-slate-400">
          Run a docking job to view 3D hydrogen bonds, hydrophobic contacts, salt bridges, and aromatic interactions.
        </div>
      ) : (
        <div className="grid gap-4 md:grid-cols-2 text-xs">
          <div className="rounded-xl border border-slate-800 bg-slate-900 p-4 space-y-3">
            <h3 className="font-semibold text-white">
              Hydrogen Bonds ({activeInteraction.hydrogen_bonds.length})
            </h3>
            {activeInteraction.hydrogen_bonds.map((hb, idx) => (
              <div key={idx} className="flex justify-between border-b border-slate-800 pb-1 text-slate-300">
                <span>
                  {hb.residue} ({hb.receptor_atom}) ↔ {hb.ligand_atom}
                </span>
                <span className="font-mono text-cyan-300">{hb.distance_angstrom} Å</span>
              </div>
            ))}

            <h3 className="pt-2 font-semibold text-white">
              Salt Bridges ({activeInteraction.salt_bridges.length}) & Aromatic π ({activeInteraction.aromatic_interactions.length})
            </h3>
            {activeInteraction.salt_bridges.map((sb, idx) => (
              <div key={`sb-${idx}`} className="flex justify-between text-amber-200">
                <span>Salt bridge: {sb.residue}</span>
                <span>{sb.distance_angstrom} Å</span>
              </div>
            ))}
            {activeInteraction.aromatic_interactions.map((ar, idx) => (
              <div key={`ar-${idx}`} className="flex justify-between text-purple-300">
                <span>Aromatic π: {ar.residue}</span>
                <span>{ar.centroid_distance_angstrom} Å</span>
              </div>
            ))}
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-900 p-4 space-y-2">
            <h3 className="font-semibold text-white">
              All Interacting Pocket Residues ({activeInteraction.interacting_residues.length})
            </h3>
            <div className="max-h-72 overflow-y-auto space-y-1.5">
              {activeInteraction.interacting_residues.map((ir) => (
                <div key={ir.residue} className="flex items-center justify-between border-b border-slate-800/70 pb-1">
                  <div>
                    <span className="font-semibold text-white">{ir.residue}</span>
                    <span className="ml-2 text-slate-400">{ir.interaction_types.join(', ')}</span>
                  </div>
                  <span className="font-mono text-slate-300">{ir.min_distance_angstrom} Å</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </section>
  )
}
