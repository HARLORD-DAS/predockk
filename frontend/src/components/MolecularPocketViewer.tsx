import React from 'react'
import type { BindingSite } from '../types'

interface Props {
  site: BindingSite | null
}

export const MolecularPocketViewer: React.FC<Props> = ({ site }) => {
  if (!site) {
    return (
      <div className="flex h-64 items-center justify-center rounded-lg border border-slate-800 bg-slate-900/60 text-sm text-slate-400">
        Select or detect a binding site to inspect the pocket geometry and docking search box.
      </div>
    )
  }

  const residues = site.residues.slice(0, 14)

  return (
    <div className="rounded-lg border border-slate-800 bg-slate-950 p-4">
      <div className="mb-3 flex items-center justify-between text-xs text-slate-400">
        <span>
          Pocket Center: ({site.center_x.toFixed(2)}, {site.center_y.toFixed(2)}, {site.center_z.toFixed(2)}) Å
        </span>
        <span>
          Search Box: {site.size_x} × {site.size_y} × {site.size_z} Å
        </span>
      </div>

      <svg viewBox="0 0 420 220" className="h-56 w-full rounded bg-slate-900/90">
        {/* Docking search grid box projection */}
        <rect
          x="90"
          y="30"
          width="240"
          height="160"
          fill="rgba(56, 189, 248, 0.08)"
          stroke="#38bdf8"
          strokeDasharray="6 4"
          strokeWidth="1.5"
          rx="6"
        />
        <line x1="210" y1="30" x2="210" y2="190" stroke="#1e293b" strokeWidth="1" />
        <line x1="90" y1="110" x2="330" y2="110" stroke="#1e293b" strokeWidth="1" />

        {/* Pocket center marker */}
        <circle cx="210" cy="110" r="6" fill="#22d3ee" />
        <text x="220" y="114" fill="#a5f3fc" fontSize="10">
          Pocket Center
        </text>

        {/* Lining residues arranged radially by distance */}
        {residues.map((res, idx) => {
          const angle = (idx / Math.max(residues.length, 1)) * Math.PI * 2
          const radius = 34 + Math.min(res.min_distance_angstrom, 7) * 9
          const x = 210 + Math.cos(angle) * radius
          const y = 110 + Math.sin(angle) * (radius * 0.72)
          return (
            <g key={`${res.chain}-${res.resname}-${res.resseq}`}>
              <line x1="210" y1="110" x2={x} y2={y} stroke="rgba(148,163,184,0.25)" strokeWidth="1" />
              <circle cx={x} cy={y} r="4.5" fill="#f59e0b" />
              <text x={x + 6} y={y + 3} fill="#e2e8f0" fontSize="9">
                {res.resname}{res.resseq}
              </text>
            </g>
          )
        })}
      </svg>

      <div className="mt-2 flex flex-wrap gap-2 text-xs text-slate-400">
        <span>Method: {site.identification_method}</span>
        {site.confidence_score !== null && <span>• Confidence: {(site.confidence_score * 100).toFixed(0)}%</span>}
        <span>• Lining residues: {site.residues.length}</span>
      </div>
    </div>
  )
}
