import React, { useEffect, useState } from 'react'
import { Crosshair } from 'lucide-react'
import { apiFetch, apiFetchText } from '../../lib/api'
import type { BindingSite, ProjectOverview } from '../../types'
import { Viewer3D } from '../Viewer3D'

interface Props {
  overview: ProjectOverview | null
  selectedSiteId: string | null
  onSelectSiteId: (id: string) => void
  onRefresh: () => Promise<void>
  onSuccess: (msg: string) => void
  onError: (msg: string) => void
}

export const BindingSiteView: React.FC<Props> = ({
  overview,
  selectedSiteId,
  onSelectSiteId,
  onRefresh,
  onSuccess,
  onError,
}) => {
  const [knownResidues, setKnownResidues] = useState('')
  const [literatureHint, setLiteratureHint] = useState('')
  const [receptorPdb, setReceptorPdb] = useState<string | null>(null)
  const [edits, setEdits] = useState<Partial<BindingSite>>({})
  const [coverageMsg, setCoverageMsg] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const protein = overview?.proteins[0] ?? null
  const sites = overview?.binding_sites ?? []
  const selectedSite = sites.find((s) => s.id === selectedSiteId) ?? sites[0] ?? null

  useEffect(() => {
    if (!protein) return
    apiFetchText(`/api/proteins/${protein.id}/structure?variant=processed`)
      .then(setReceptorPdb)
      .catch(() => setReceptorPdb(null))
  }, [protein?.id, protein?.structure_version])

  useEffect(() => {
    if (selectedSite) {
      setEdits(selectedSite)
    }
  }, [selectedSite?.id])

  async function handleDetect() {
    if (!protein) return
    setBusy(true)
    try {
      const nums = knownResidues
        .split(/[,\s]+/)
        .map((s) => Number(s.trim()))
        .filter((n) => Number.isInteger(n) && n > 0)
      await apiFetch(`/api/proteins/${protein.id}/binding-sites/detect`, {
        method: 'POST',
        body: JSON.stringify({
          known_residue_numbers: nums.length ? nums : null,
          literature_hint: literatureHint.trim() || null,
        }),
      })
      await onRefresh()
      onSuccess('Candidate binding pocket(s) computed from structure.')
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Binding-site detection failed')
    } finally {
      setBusy(false)
    }
  }

  async function handleConfirm(status: 'confirmed' | 'rejected') {
    if (!selectedSite) return
    setBusy(true)
    try {
      const res = await apiFetch<{ binding_site: BindingSite; pocket_coverage: { covered_ratio: number; uncovered_residues: string[] } }>(
        `/api/binding-sites/${selectedSite.id}/confirm`,
        {
          method: 'PATCH',
          body: JSON.stringify({
            chain_id: edits.chain_id || selectedSite.chain_id || 'A',
            center_x: Number(edits.center_x ?? selectedSite.center_x),
            center_y: Number(edits.center_y ?? selectedSite.center_y),
            center_z: Number(edits.center_z ?? selectedSite.center_z),
            size_x: Number(edits.size_x ?? selectedSite.size_x),
            size_y: Number(edits.size_y ?? selectedSite.size_y),
            size_z: Number(edits.size_z ?? selectedSite.size_z),
            confirmation_status: status,
          }),
        },
      )
      setCoverageMsg(
        `Search box covers ${(res.pocket_coverage.covered_ratio * 100).toFixed(0)}% of pocket residues.` +
          (res.pocket_coverage.uncovered_residues.length
            ? ` Uncovered: ${res.pocket_coverage.uncovered_residues.join(', ')}`
            : ''),
      )
      await onRefresh()
      onSuccess(`Binding site marked as ${status}.`)
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Failed to update binding site')
    } finally {
      setBusy(false)
    }
  }

  const highlightRes = (selectedSite?.residues ?? []).slice(0, 20).map((r) => r.resseq)

  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Crosshair className="h-5 w-5 text-cyan-400" />
          <h2 className="text-lg font-bold text-white">Binding-Site Identification & Confirmation</h2>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <input
            value={knownResidues}
            onChange={(e) => setKnownResidues(e.target.value)}
            placeholder="Known residues e.g. 745, 790, 855"
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white"
          />
          <input
            value={literatureHint}
            onChange={(e) => setLiteratureHint(e.target.value)}
            placeholder="Literature note (optional)"
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white"
          />
          <button
            onClick={handleDetect}
            disabled={!protein || busy}
            className="rounded-lg border border-cyan-500/60 px-3 py-1.5 text-xs font-medium text-cyan-300 hover:bg-cyan-500/10 disabled:opacity-50"
          >
            Detect Pocket
          </button>
        </div>
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        <div className="space-y-3">
          {sites.map((s) => (
            <div
              key={s.id}
              onClick={() => onSelectSiteId(s.id)}
              className={`cursor-pointer rounded-xl border p-4 text-xs transition ${
                s.id === selectedSite?.id ? 'border-cyan-500 bg-slate-900' : 'border-slate-800 bg-slate-900/60 hover:border-slate-700'
              }`}
            >
              <div className="flex items-center justify-between">
                <span className="font-semibold text-white">{s.identification_method}</span>
                <span
                  className={`rounded px-2 py-0.5 text-[11px] ${
                    s.confirmation_status === 'confirmed'
                      ? 'bg-emerald-500/15 text-emerald-300'
                      : s.confirmation_status === 'rejected'
                        ? 'bg-rose-500/15 text-rose-300'
                        : 'bg-amber-500/15 text-amber-300'
                  }`}
                >
                  {s.confirmation_status}
                </span>
              </div>
              <p className="mt-1 text-slate-400">
                Chain {s.chain_id || 'A'} • Center ({s.center_x}, {s.center_y}, {s.center_z}) • Box {s.size_x}×{s.size_y}×{s.size_z} Å
                {s.confidence_score !== null && ` • Confidence ${(s.confidence_score * 100).toFixed(0)}%`}
              </p>
              {s.limitations && <p className="mt-1 text-amber-300/90">{s.limitations}</p>}
            </div>
          ))}

          {selectedSite && (
            <div className="rounded-xl border border-slate-800 bg-slate-900 p-4 text-xs space-y-3">
              <div className="font-semibold text-white">Grid Box Coordinates & Confirmation</div>
              <div className="grid grid-cols-3 gap-2">
                {(['center_x', 'center_y', 'center_z', 'size_x', 'size_y', 'size_z'] as const).map((field) => (
                  <label key={field}>
                    <span className="text-slate-400">{field}</span>
                    <input
                      type="number"
                      step="0.2"
                      value={Number(edits[field] ?? selectedSite[field])}
                      onChange={(e) => setEdits({ ...edits, [field]: Number(e.target.value) })}
                      className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 text-white"
                    />
                  </label>
                ))}
              </div>
              {coverageMsg && <div className="rounded bg-cyan-500/10 p-2 text-cyan-200">{coverageMsg}</div>}
              <div className="flex gap-2">
                <button
                  onClick={() => handleConfirm('confirmed')}
                  disabled={busy}
                  className="rounded-lg bg-emerald-600 px-3 py-2 font-semibold text-white hover:bg-emerald-500"
                >
                  Confirm Binding Site for Docking
                </button>
                <button
                  onClick={() => handleConfirm('rejected')}
                  disabled={busy}
                  className="rounded-lg border border-rose-500/50 px-3 py-2 text-rose-300"
                >
                  Reject
                </button>
              </div>
            </div>
          )}
        </div>

        <div className="space-y-4">
          <Viewer3D
            receptorPdb={receptorPdb}
            bindingSite={edits.center_x !== undefined ? edits : selectedSite}
            highlightResidues={highlightRes}
            heightClass="h-96"
          />

          {selectedSite && selectedSite.residues.length > 0 && (
            <div className="rounded-xl border border-slate-800 bg-slate-900 p-4 text-xs">
              <div className="mb-2 font-semibold text-white">Pocket-Lining Residues ({selectedSite.residues.length})</div>
              <div className="flex flex-wrap gap-1.5">
                {selectedSite.residues.slice(0, 24).map((r) => (
                  <span key={`${r.chain}-${r.resseq}`} className="rounded bg-slate-950 px-2 py-1 text-[11px] text-slate-300">
                    {r.chain}:{r.resname}{r.resseq} ({r.min_distance_angstrom} Å)
                  </span>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </section>
  )
}
