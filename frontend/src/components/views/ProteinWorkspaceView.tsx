import React, { useEffect, useState } from 'react'
import { Download, RefreshCw, ShieldCheck, Upload } from 'lucide-react'
import { apiFetch, apiFetchText, uploadWithProgress } from '../../lib/api'
import type { ProjectOverview, ProteinRecord } from '../../types'
import { Viewer3D } from '../Viewer3D'

interface Props {
  mode: 'protein_upload' | 'protein_validation'
  selectedProjectId: string | null
  overview: ProjectOverview | null
  onRefresh: () => Promise<void>
  onSuccess: (msg: string) => void
  onError: (msg: string) => void
}

export const ProteinWorkspaceView: React.FC<Props> = ({
  mode,
  selectedProjectId,
  overview,
  onRefresh,
  onSuccess,
  onError,
}) => {
  const [file, setFile] = useState<File | null>(null)
  const [preferredChain, setPreferredChain] = useState('')
  const [uploadPct, setUploadPct] = useState<number | null>(null)
  const [submitting, setSubmitting] = useState(false)

  const [activeProteinId, setActiveProteinId] = useState<string | null>(null)
  const [receptorPdbText, setReceptorPdbText] = useState<string | null>(null)
  const [switchChain, setSwitchChain] = useState('')

  const proteins = overview?.proteins ?? []
  const activeProtein: ProteinRecord | null =
    proteins.find((p) => p.id === activeProteinId) ?? proteins[0] ?? null
  const activeAnalysis = overview?.analyses.find((a) => a.protein_id === activeProtein?.id) ?? null

  useEffect(() => {
    if (!activeProtein) {
      setReceptorPdbText(null)
      return
    }
    setSwitchChain(activeProtein.selected_chain || '')
    apiFetchText(`/api/proteins/${activeProtein.id}/structure?variant=processed`)
      .then(setReceptorPdbText)
      .catch(() => setReceptorPdbText(null))
  }, [activeProtein?.id, activeProtein?.structure_version])

  async function handleUpload(e: React.FormEvent) {
    e.preventDefault()
    if (!selectedProjectId || !file) return
    setSubmitting(true)
    setUploadPct(0)
    try {
      const form = new FormData()
      form.append('file', file)
      if (preferredChain.trim()) form.append('preferred_chain', preferredChain.trim())
      await uploadWithProgress(`/api/projects/${selectedProjectId}/proteins/upload`, form, setUploadPct)
      setFile(null)
      await onRefresh()
      onSuccess('Protein uploaded to private Supabase Storage, validated with Biopython, and prepared for docking.')
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Protein upload failed')
    } finally {
      setSubmitting(false)
      setUploadPct(null)
    }
  }

  async function handleRevalidateChain() {
    if (!activeProtein) return
    setSubmitting(true)
    try {
      await apiFetch(`/api/proteins/${activeProtein.id}/revalidate`, {
        method: 'POST',
        body: JSON.stringify({ preferred_chain: switchChain.trim() || null }),
      })
      await onRefresh()
      onSuccess(`Re-validated protein on chain ${switchChain || 'auto'} (v${activeProtein.structure_version + 1}).`)
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Re-validation failed')
    } finally {
      setSubmitting(false)
    }
  }

  async function handleDownloadSigned(path: string) {
    try {
      const res = await apiFetch<{ signed_url: string }>(
        `/api/storage/signed-url?storage_path=${encodeURIComponent(path)}`,
      )
      if (res.signed_url) window.open(res.signed_url, '_blank', 'noopener,noreferrer')
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Signed URL creation failed')
    }
  }

  if (mode === 'protein_upload') {
    return (
      <section className="max-w-2xl rounded-xl border border-slate-800 bg-slate-900 p-6 space-y-4">
        <div className="flex items-center gap-2">
          <Upload className="h-5 w-5 text-cyan-400" />
          <h2 className="text-lg font-bold text-white">Protein Structure Upload</h2>
        </div>
        <p className="text-xs text-slate-400">
          Upload an experimental or predicted protein receptor (<code>.pdb</code>, <code>.cif</code>, <code>.mmcif</code>,{' '}
          <code>.pdbqt</code>). Original files are never overwritten and are stored in private Supabase Storage buckets.
        </p>
        <form onSubmit={handleUpload} className="space-y-4">
          <label className="flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed border-slate-700 bg-slate-950 p-8 text-center hover:border-cyan-500/60">
            <Upload className="mb-2 h-8 w-8 text-cyan-400" />
            <span className="text-sm font-medium text-white">
              {file ? `${file.name} (${(file.size / 1024).toFixed(1)} KB)` : 'Choose PDB / mmCIF / PDBQT structure file'}
            </span>
            <span className="mt-1 text-xs text-slate-500">Maximum 50 MB • Validated with Biopython + Meeko</span>
            <input
              type="file"
              accept=".pdb,.cif,.mmcif,.pdbqt"
              required
              onChange={(e) => setFile(e.target.files?.[0] || null)}
              className="hidden"
            />
          </label>

          <div>
            <label className="mb-1 block text-xs text-slate-400">Preferred Chain ID (optional)</label>
            <input
              value={preferredChain}
              onChange={(e) => setPreferredChain(e.target.value)}
              placeholder="Leave blank to automatically select longest polypeptide chain"
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
            />
          </div>

          {uploadPct !== null && (
            <div className="space-y-1">
              <div className="flex justify-between text-xs text-cyan-300">
                <span>{uploadPct < 100 ? 'Uploading structure...' : 'Running Biopython & Meeko validation...'}</span>
                <span>{uploadPct}%</span>
              </div>
              <div className="h-2 overflow-hidden rounded-full bg-slate-800">
                <div className="h-full bg-cyan-500 transition-all" style={{ width: `${uploadPct}%` }} />
              </div>
            </div>
          )}

          <button
            type="submit"
            disabled={!selectedProjectId || !file || submitting}
            className="rounded-lg bg-cyan-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-cyan-500 disabled:opacity-50"
          >
            {submitting ? 'Processing Protein Structure...' : 'Upload & Analyze Structure'}
          </button>
        </form>
      </section>
    )
  }

  const obs = (activeAnalysis?.structural_observations ?? {}) as Record<string, any>
  const chains = (obs.chains ?? activeAnalysis?.quality_report.chains ?? []) as Array<{ chain_id: string; residue_count: number }>
  const warnings = activeAnalysis?.quality_report.warnings ?? []

  return (
    <section className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <ShieldCheck className="h-5 w-5 text-cyan-400" />
          <h2 className="text-lg font-bold text-white">Protein Validation Workspace</h2>
        </div>
        {proteins.length > 0 && (
          <select
            value={activeProtein?.id || ''}
            onChange={(e) => setActiveProteinId(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white"
          >
            {proteins.map((p) => (
              <option key={p.id} value={p.id}>
                {p.protein_name} ({p.original_filename}) — v{p.structure_version}
              </option>
            ))}
          </select>
        )}
      </div>

      {!activeProtein ? (
        <div className="rounded-xl border border-slate-800 bg-slate-900 p-8 text-center text-xs text-slate-400">
          No protein uploaded for this project yet.
        </div>
      ) : (
        <div className="grid gap-5 lg:grid-cols-2">
          <div className="space-y-4">
            <Viewer3D receptorPdb={receptorPdbText} heightClass="h-96" />

            <div className="rounded-xl border border-slate-800 bg-slate-900 p-4 text-xs space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-semibold text-white">Receptor Chain & Version Controls</span>
                <span className="rounded-full bg-cyan-500/15 px-2.5 py-0.5 text-cyan-300">
                  {activeProtein.validation_status} • v{activeProtein.structure_version}
                </span>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <select
                  value={switchChain}
                  onChange={(e) => setSwitchChain(e.target.value)}
                  className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs"
                >
                  {chains.map((c) => (
                    <option key={c.chain_id} value={c.chain_id}>
                      Chain {c.chain_id} ({c.residue_count} residues)
                    </option>
                  ))}
                </select>
                <button
                  onClick={handleRevalidateChain}
                  disabled={submitting}
                  className="flex items-center gap-1.5 rounded bg-cyan-600 px-3 py-1.5 font-medium text-white hover:bg-cyan-500 disabled:opacity-50"
                >
                  <RefreshCw className={`h-3.5 w-3.5 ${submitting ? 'animate-spin' : ''}`} />
                  Re-prepare Selected Chain
                </button>
              </div>
              <div className="flex flex-wrap gap-2 pt-1">
                <button
                  onClick={() => handleDownloadSigned(activeProtein.storage_path)}
                  className="flex items-center gap-1 rounded border border-slate-700 px-2.5 py-1 text-slate-300 hover:bg-slate-800"
                >
                  <Download className="h-3 w-3" /> Original File
                </button>
                {activeProtein.processed_storage_path && (
                  <button
                    onClick={() => handleDownloadSigned(activeProtein.processed_storage_path!)}
                    className="flex items-center gap-1 rounded border border-slate-700 px-2.5 py-1 text-slate-300 hover:bg-slate-800"
                  >
                    <Download className="h-3 w-3" /> Cleaned PDB
                  </button>
                )}
                {activeProtein.prepared_receptor_path && (
                  <button
                    onClick={() => handleDownloadSigned(activeProtein.prepared_receptor_path!)}
                    className="flex items-center gap-1 rounded border border-slate-700 px-2.5 py-1 text-slate-300 hover:bg-slate-800"
                  >
                    <Download className="h-3 w-3" /> Prepared PDBQT
                  </button>
                )}
              </div>
            </div>
          </div>

          <div className="space-y-4 text-xs">
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
              <Metric label="Total Atoms" value={activeAnalysis?.quality_report.total_atoms ?? activeAnalysis?.quality_report.atom_count ?? 0} />
              <Metric label="Missing Residues" value={activeAnalysis?.missing_residues.length ?? 0} />
              <Metric label="Missing Atoms (Res)" value={activeAnalysis?.missing_atoms.length ?? 0} />
              <Metric label="Waters Removed" value={activeAnalysis?.quality_report.waters_count ?? 0} />
              <Metric label="Metal Ions / Cofactors" value={`${activeAnalysis?.quality_report.metal_ion_count ?? 0} / ${activeAnalysis?.quality_report.cofactor_count ?? 0}`} />
              <Metric label="Co-cryst. Ligands" value={activeAnalysis?.quality_report.cocrystallized_ligand_count ?? 0} />
            </div>

            {warnings.length > 0 && (
              <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 p-4 text-amber-200">
                <div className="mb-1.5 font-semibold">Protein Analysis Agent Report & Quality Warnings</div>
                <ul className="list-disc space-y-1 pl-4">
                  {warnings.map((w, i) => (
                    <li key={i}>{w}</li>
                  ))}
                </ul>
              </div>
            )}

            {activeProtein.sequence && (
              <div className="rounded-xl border border-slate-800 bg-slate-900 p-4">
                <div className="mb-1 font-semibold text-white">
                  Chain {activeProtein.selected_chain} Sequence ({activeProtein.sequence.length} aa)
                </div>
                <div className="max-h-24 overflow-y-auto break-all rounded bg-slate-950 p-2 font-mono text-[11px] text-slate-300">
                  {activeProtein.sequence}
                </div>
              </div>
            )}

            {(activeAnalysis?.missing_atoms.length ?? 0) > 0 && (
              <div className="rounded-xl border border-slate-800 bg-slate-900 p-4">
                <div className="mb-2 font-semibold text-white">Incomplete Residues (Missing Heavy Atoms)</div>
                <div className="max-h-36 overflow-y-auto">
                  <table className="w-full text-left text-[11px]">
                    <thead className="text-slate-400">
                      <tr>
                        <th className="py-1">Chain</th>
                        <th>Residue</th>
                        <th>Observed / Expected</th>
                      </tr>
                    </thead>
                    <tbody>
                      {activeAnalysis!.missing_atoms.slice(0, 20).map((m, idx) => (
                        <tr key={idx} className="border-t border-slate-800">
                          <td className="py-1">{m.chain}</td>
                          <td>{m.resname}{m.resseq}</td>
                          <td>{m.observed_heavy_atoms} / {m.expected_heavy_atoms}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </section>
  )
}

function Metric({ label, value }: { label: string; value: number | string }) {
  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900 p-3">
      <div className="text-[11px] text-slate-400">{label}</div>
      <div className="mt-1 text-base font-bold text-white">{value}</div>
    </div>
  )
}
