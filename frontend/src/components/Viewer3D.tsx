import React, { useEffect, useRef } from 'react'
import * as $3Dmol from '3dmol'
import type { BindingSite } from '../types'

interface Viewer3DProps {
  receptorPdb: string | null
  posePdb?: string | null
  bindingSite?: Partial<BindingSite> | null
  highlightResidues?: number[]
  heightClass?: string
}

export const Viewer3D: React.FC<Viewer3DProps> = ({
  receptorPdb,
  posePdb,
  bindingSite,
  highlightResidues = [],
  heightClass = 'h-80',
}) => {
  const containerRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    const el = containerRef.current
    if (!el || !receptorPdb) return

    el.innerHTML = ''
    let viewer: any
    try {
      viewer = $3Dmol.createViewer(el, {
        backgroundColor: '#020617',
        antialias: true,
      })

      viewer.addModel(receptorPdb, 'pdb')
      viewer.setStyle({ model: 0 }, { cartoon: { color: 'spectrum', opacity: 0.9 } })

      // Show heteroatoms / cofactors if present
      viewer.setStyle({ model: 0, hetflag: true }, { stick: { radius: 0.16, colorscheme: 'cyanCarbon' } })

      if (highlightResidues.length > 0) {
        viewer.addStyle(
          { model: 0, resi: highlightResidues },
          { stick: { radius: 0.18, colorscheme: 'orangeCarbon' } },
        )
      }

      if (posePdb) {
        viewer.addModel(posePdb, 'pdb')
        viewer.setStyle({ model: 1 }, { stick: { radius: 0.25, colorscheme: 'greenCarbon' } })
      }

      // Draw docking grid box if coordinates are provided
      if (
        bindingSite &&
        typeof bindingSite.center_x === 'number' &&
        typeof bindingSite.center_y === 'number' &&
        typeof bindingSite.center_z === 'number' &&
        typeof bindingSite.size_x === 'number' &&
        typeof bindingSite.size_y === 'number' &&
        typeof bindingSite.size_z === 'number'
      ) {
        viewer.addBox({
          center: { x: bindingSite.center_x, y: bindingSite.center_y, z: bindingSite.center_z },
          dimensions: { w: bindingSite.size_x, h: bindingSite.size_y, d: bindingSite.size_z },
          color: '#38bdf8',
          opacity: 0.22,
          wireframe: true,
        })
      }

      if (posePdb) {
        viewer.zoomTo({ model: 1 }, 800)
      } else if (bindingSite && typeof bindingSite.center_x === 'number') {
        viewer.zoomTo({ model: 0 }, 800)
      } else {
        viewer.zoomTo()
      }
      viewer.render()
    } catch {
      el.innerHTML =
        '<div class="flex h-full items-center justify-center text-xs text-slate-400">3D WebGL preview unavailable in this browser context.</div>'
    }

    return () => {
      if (viewer && typeof viewer.clear === 'function') {
        try {
          viewer.clear()
        } catch {
          // ignore cleanup errors
        }
      }
    }
  }, [receptorPdb, posePdb, bindingSite, highlightResidues])

  if (!receptorPdb) {
    return (
      <div className={`flex ${heightClass} items-center justify-center rounded-xl border border-slate-800 bg-slate-950 text-xs text-slate-400`}>
        Upload or select a validated protein structure to render the interactive 3D molecular view.
      </div>
    )
  }

  return (
    <div className="overflow-hidden rounded-xl border border-slate-800 bg-slate-950">
      <div ref={containerRef} className={`relative w-full ${heightClass}`} />
      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-800 bg-slate-900/80 px-3 py-1.5 text-[11px] text-slate-400">
        <span>Drag to rotate • Scroll to zoom • Right-drag to pan (3Dmol.js WebGL)</span>
        {bindingSite && typeof bindingSite.center_x === 'number' && (
          <span className="text-cyan-300">
            Box ({bindingSite.center_x.toFixed(1)}, {bindingSite.center_y?.toFixed(1)}, {bindingSite.center_z?.toFixed(1)}) Å
          </span>
        )}
      </div>
    </div>
  )
}
