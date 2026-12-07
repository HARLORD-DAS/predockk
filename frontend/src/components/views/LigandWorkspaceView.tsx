import React, { useEffect, useState } from 'react'
import { Database, FlaskConical, Search, Trash2, Upload } from 'lucide-react'
import { apiFetch, apiFetchText } from '../../lib/api'
import type { ProjectOverview } from '../../types'

export interface ExternalSearchHit {
  source: string
  pubchem_id: string | null
  chembl_id: string | null
  ligand_name: string
  smiles: string
  molecular_formula: string | null
  molecular_weight: number | null
}

interface Props {
  mode: 'ligand_library' | 'ligand_screening'
  selectedProjectId: string | null
  overview: ProjectOverview | null
  onRefresh: () => Promise<void>
  onSuccess: (msg: string) => void
  onError: (msg: string) => void
}

export const LigandWorkspaceView: React.FC<Props> = ({
  mode,
  selectedProjectId,
  overview,
  onRefresh,
  onSuccess,
  onError,
}) => {
  const [query, setQuery] = useState('')
  const [sourceFilter, setSourceFilter] = useState<'all' | 'pubchem' | 'chembl'>('all')
  const [hits, setHits] = useState<ExternalSearchHit[]>([])
  const [ligandName, setLigandName] = useState('')
  const [smiles, setSmiles] = useState('')
  const [previewSvg, setPreviewSvg] = useState<string | null>(null)
  const [file, setFile] = useState<File | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (!smiles.trim()) {
      setPreviewSvg(null)
      return
    }
    const timer = setTimeout(() => {
      apiFetchText(`/api/ligands/preview-svg?smiles=${encodeURIComponent(smiles.trim())}`)
        .then(setPreviewSvg)
        .catch(() => setPreviewSvg(null))
    }, 300)
    return () => clearTimeout(timer)
  }, [smiles])

  async function handleSearch(e: React.FormEvent) {
    e.preventDefault()
    if (!query.trim()) return
    setBusy(true)
    try {
      const res = await apiFetch<{ results: ExternalSearchHit[] }>(
        `/api/ligands/search?q=${encodeURIComponent(query.trim())}&source=${sourceFilter}`,
      )
      setHits(res.results)
    } catch (err) {
      onError(err instanceof Error ? err.message : 'External database search failed')
    } finally {
      setBusy(false)
    }
  }

  async function handleAddLigand(hit?: ExternalSearchHit) {
    if (!selectedProjectId) return
    setBusy(true)
    try {
      await apiFetch(`/api/projects/${selectedProjectId}/ligands`, {
        method: 'POST',
        body: JSON.stringify({
          ligand_name: hit ? hit.ligand_name : ligandName || 'Custom_Ligand',
          smiles: hit ? hit.smiles : smiles,
          pubchem_id: hit?.pubchem_id ?? null,
          chembl_id: hit?.chembl_id ?? null,
        }),
      })
      if (!hit) {
        setLigandName('')
        setSmiles('')
      }
      await onRefresh()
      onSuccess('Ligand validated with RDKit, 3D conformer generated, and PDBQT stored.')
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Ligand preparation failed')
    } finally {
      setBusy(false)
    }
  }

  async function handleUpload(e: React.FormEvent) {
    e.preventDefault()
    if (!selectedProjectId || !file) return
    setBusy(true)
    try {
      const form = new FormData()
      form.append('file', file)
      if (ligandName.trim()) form.append('ligand_name', ligandName.trim())
      await apiFetch(`/api/projects/${selectedProjectId}/ligands/upload`, {
        method: 'POST',
        body: form,
      })
      setFile(null)
      await onRefresh()
      onSuccess('Uploaded ligand file validated and prepared as PDBQT.')
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Ligand file upload failed')
    } finally {
      setBusy(false)
    }
  }

  async function handleDelete(ligandId: string) {
    if (!selectedProjectId) return
    try {
      await apiFetch(`/api/projects/${selectedProjectId}/ligands/${ligandId}`, { method: 'DELETE' })
      await onRefresh()
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Delete failed')
    }
  }

  if (mode === 'ligand_screening') {
    const ligands = overview?.ligands ?? []
    return (
      <section className="space-y-4">
        <div className="flex items-center gap-2">
          <FlaskConical className="h-5 w-5 text-cyan-400" />
          <h2 className="text-lg font-bold text-white">Ligand Screening & RDKit Descriptors</h2>
        </div>
        <div className="overflow-x-auto rounded-xl border border-slate-800 bg-slate-900">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-800 bg-slate-950 text-slate-400">
              <tr>
                <th className="p-3">Ligand</th>
                <th className="p-3">IDs</th>
                <th className="p-3">Formula</th>
                <th className="p-3">MW</th>
                <th className="p-3">cLogP</th>
                <th className="p-3">HBD / HBA</th>
                <th className="p-3">TPSA</th>
                <th className="p-3">RotBonds</th>
                <th className="p-3">QED</th>
                <th className="p-3">Ro5 Violations</th>
                <th className="p-3">Action</th>
              </tr>
            </thead>
            <tbody>
              {ligands.map((l) => {
                const violations = Number(l.descriptors?.lipinski_violations ?? 0)
                return (
                  <tr key={l.id} className="border-b border-slate-800/60">
                    <td className="p-3 font-medium text-white">
                      <div>{l.ligand_name}</div>
                      <div className="max-w-xs truncate font-mono text-[10px] text-slate-500">{l.smiles}</div>
                    </td>
                    <td className="p-3 text-slate-400">
                      {l.pubchem_id && <div>CID: {l.pubchem_id}</div>}
                      {l.chembl_id && <div>{l.chembl_id}</div>}
                    </td>
                    <td className="p-3">{l.molecular_formula}</td>
                    <td className="p-3">{l.molecular_weight}</td>
                    <td className="p-3">{String(l.descriptors?.clogp ?? '-')}</td>
                    <td className="p-3">{`${l.descriptors?.hbd ?? '-'} / ${l.descriptors?.hba ?? '-'}`}</td>
                    <td className="p-3">{String(l.descriptors?.tpsa ?? '-')}</td>
                    <td className="p-3">{String(l.descriptors?.rotatable_bonds ?? '-')}</td>
                    <td className="p-3">{String(l.descriptors?.qed ?? '-')}</td>
                    <td className="p-3">
                      <span
                        className={`rounded px-2 py-0.5 ${
                          violations === 0 ? 'bg-emerald-500/15 text-emerald-300' : 'bg-amber-500/15 text-amber-300'
                        }`}
                      >
                        {violations}
                      </span>
                    </td>
                    <td className="p-3">
                      <button
                        onClick={() => handleDelete(l.id)}
                        className="rounded p-1 text-slate-400 hover:bg-rose-500/10 hover:text-rose-400"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      </section>
    )
  }

  return (
    <section className="space-y-5">
      <div className="flex items-center gap-2">
        <Database className="h-5 w-5 text-cyan-400" />
        <h2 className="text-lg font-bold text-white">Ligand Library (PubChem, ChEMBL, SMILES & SDF/MOL)</h2>
      </div>

      <form onSubmit={handleSearch} className="flex flex-wrap gap-2">
        <select
          value={sourceFilter}
          onChange={(e) => setSourceFilter(e.target.value as 'all' | 'pubchem' | 'chembl')}
          className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
        >
          <option value="all">PubChem + ChEMBL</option>
          <option value="pubchem">PubChem Only</option>
          <option value="chembl">ChEMBL Only</option>
        </select>
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search compound name (e.g. erlotinib, gefitinib, imatinib, aspirin)"
          className="flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
        />
        <button
          type="submit"
          disabled={busy}
          className="flex items-center gap-1.5 rounded-lg bg-cyan-600 px-4 py-2 text-sm font-semibold text-white hover:bg-cyan-500"
        >
          <Search className="h-4 w-4" />
          Search
        </button>
      </form>

      {hits.length > 0 && (
        <div className="rounded-xl border border-slate-800 bg-slate-900 p-4 space-y-2">
          {hits.map((h, i) => (
            <div key={i} className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-2 text-xs last:border-0">
              <div className="min-w-0 flex-1">
                <span className="font-semibold text-white">{h.ligand_name}</span>{' '}
                <span className="text-cyan-400">
                  [{h.source} {h.pubchem_id || h.chembl_id}]
                </span>
                <div className="truncate font-mono text-[11px] text-slate-400">{h.smiles}</div>
              </div>
              <button
                onClick={() => handleAddLigand(h)}
                disabled={busy}
                className="rounded-lg bg-cyan-600 px-3 py-1.5 font-medium text-white hover:bg-cyan-500"
              >
                Validate & Prepare
              </button>
            </div>
          ))}
        </div>
      )}

      <div className="grid gap-4 md:grid-cols-2">
        <div className="rounded-xl border border-slate-800 bg-slate-900 p-4 space-y-3">
          <h3 className="text-sm font-semibold text-white">Add Ligand from SMILES (with 2D RDKit Preview)</h3>
          <input
            value={ligandName}
            onChange={(e) => setLigandName(e.target.value)}
            placeholder="Ligand name"
            className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
          />
          <input
            value={smiles}
            onChange={(e) => setSmiles(e.target.value)}
            placeholder="SMILES e.g. CC(=O)Oc1ccccc1C(=O)O"
            className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 font-mono text-xs text-white"
          />
          {previewSvg && (
            <div
              className="flex justify-center rounded-lg border border-slate-800 bg-slate-100 p-2"
              dangerouslySetInnerHTML={{ __html: previewSvg }}
            />
          )}
          <button
            onClick={() => handleAddLigand()}
            disabled={!smiles.trim() || busy}
            className="rounded-lg bg-cyan-600 px-3 py-2 text-xs font-semibold text-white disabled:opacity-50"
          >
            Validate SMILES & Prepare PDBQT
          </button>
        </div>

        <form onSubmit={handleUpload} className="rounded-xl border border-slate-800 bg-slate-900 p-4 space-y-3">
          <h3 className="text-sm font-semibold text-white">Upload SDF / MOL / SMI File</h3>
          <input
            type="file"
            accept=".sdf,.mol,.smi,.smiles"
            onChange={(e) => setFile(e.target.files?.[0] || null)}
            className="w-full rounded border border-slate-700 bg-slate-950 p-3 text-xs text-slate-300"
          />
          <button
            type="submit"
            disabled={!file || busy}
            className="flex items-center gap-1.5 rounded-lg bg-cyan-600 px-3 py-2 text-xs font-semibold text-white disabled:opacity-50"
          >
            <Upload className="h-3.5 w-3.5" />
            Upload & Prepare Ligand
          </button>
        </form>
      </div>
    </section>
  )
}
