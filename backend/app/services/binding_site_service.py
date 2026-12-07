import io
from typing import Any, Optional

import numpy as np
from Bio.PDB import MMCIFParser, PDBParser
from scipy.spatial import cKDTree

from app.services.protein_service import COFACTOR_RESNAMES, METAL_ION_RESNAMES, WATER_RESNAMES


def _load_structure(raw_bytes: bytes, structure_format: str):
    text = raw_bytes.decode("utf-8", errors="replace")
    handle = io.StringIO(text)
    if structure_format == "pdb":
        return PDBParser(QUIET=True).get_structure("protein", handle)
    if structure_format in {"cif", "mmcif"}:
        return MMCIFParser(QUIET=True).get_structure("protein", handle)
    return None


def _residue_pocket_list(chain, center: np.ndarray, radius: float = 6.0) -> list[dict[str, Any]]:
    residues = []
    for res in chain:
        hetflag, resseq, _ = res.id
        if hetflag != " ":
            continue
        coords = np.array([a.get_coord() for a in res.get_atoms()], dtype=float)
        if coords.size == 0:
            continue
        min_dist = float(np.min(np.linalg.norm(coords - center, axis=1)))
        if min_dist <= radius:
            residues.append({
                "chain": chain.id,
                "resname": res.get_resname().strip(),
                "resseq": int(resseq),
                "min_distance_angstrom": round(min_dist, 2),
            })
    residues.sort(key=lambda r: r["min_distance_angstrom"])
    return residues


def identify_binding_sites(
    raw_bytes: bytes,
    structure_format: str,
    selected_chain: str,
    known_residue_numbers: Optional[list[int]] = None,
    literature_hint: Optional[str] = None,
) -> list[dict[str, Any]]:
    """
    Identify candidate binding sites from the actual uploaded protein structure.
    Never invents arbitrary coordinates: uses (1) co-crystallised ligands,
    (2) user/literature-supported active-site residues, or (3) 3D geometric
    cavity detection over receptor heavy atoms.
    """
    if structure_format == "pdbqt":
        # Compute heavy atom coordinates directly from PDBQT ATOM lines
        coords = []
        for line in raw_bytes.decode("utf-8", errors="replace").splitlines():
            if line.startswith("ATOM  "):
                coords.append([
                    float(line[30:38]),
                    float(line[38:46]),
                    float(line[46:54]),
                ])
        if not coords:
            raise ValueError("PDBQT structure contains no ATOM coordinates for pocket detection")
        return _detect_geometric_pockets(np.array(coords, dtype=float), [], selected_chain)

    structure = _load_structure(raw_bytes, structure_format)
    model = next(structure.get_models())
    chain = model[selected_chain] if selected_chain in model else next(model.get_chains())
    candidates: list[dict[str, Any]] = []

    # 1. Co-crystallised ligands across the model (prefer selected chain)
    for ch in model:
        for res in ch:
            hetflag, resseq, _ = res.id
            resname = res.get_resname().strip().upper()
            if hetflag == " " or resname in WATER_RESNAMES or resname in METAL_ION_RESNAMES or resname in COFACTOR_RESNAMES:
                continue
            heavy_coords = np.array(
                [a.get_coord() for a in res.get_atoms() if (a.element or "").strip().upper() != "H"],
                dtype=float,
            )
            if len(heavy_coords) < 6:
                continue
            center = np.mean(heavy_coords, axis=0)
            span = np.max(heavy_coords, axis=0) - np.min(heavy_coords, axis=0)
            size = np.maximum(span + 8.0, 18.0)
            pocket_residues = _residue_pocket_list(chain, center, radius=6.5)
            candidates.append({
                "chain_id": ch.id,
                "center_x": round(float(center[0]), 3),
                "center_y": round(float(center[1]), 3),
                "center_z": round(float(center[2]), 3),
                "size_x": round(float(size[0]), 2),
                "size_y": round(float(size[1]), 2),
                "size_z": round(float(size[2]), 2),
                "residues": pocket_residues[:30],
                "identification_method": f"cocrystallized_ligand:{resname}_{resseq}",
                "confidence_score": 0.92 if ch.id == chain.id else 0.78,
                "limitations": "Derived from co-crystallised ligand coordinates; confirm whether allosteric or orthosteric pocket is desired.",
                "confirmation_status": "pending_confirmation",
            })

    # 2. Known / literature-supported residues
    if known_residue_numbers:
        res_coords = []
        matched_residues = []
        wanted = set(known_residue_numbers)
        for res in chain:
            hetflag, resseq, _ = res.id
            if hetflag == " " and int(resseq) in wanted:
                pts = [a.get_coord() for a in res.get_atoms() if (a.element or "").strip().upper() != "H"]
                res_coords.extend(pts)
                matched_residues.append({
                    "chain": chain.id,
                    "resname": res.get_resname().strip(),
                    "resseq": int(resseq),
                    "min_distance_angstrom": 0.0,
                })
        if res_coords:
            arr = np.array(res_coords, dtype=float)
            center = np.mean(arr, axis=0)
            span = np.max(arr, axis=0) - np.min(arr, axis=0)
            size = np.maximum(span + 8.0, 20.0)
            candidates.append({
                "chain_id": chain.id,
                "center_x": round(float(center[0]), 3),
                "center_y": round(float(center[1]), 3),
                "center_z": round(float(center[2]), 3),
                "size_x": round(float(size[0]), 2),
                "size_y": round(float(size[1]), 2),
                "size_z": round(float(size[2]), 2),
                "residues": matched_residues,
                "identification_method": "known_active_site_residues" + (f" ({literature_hint})" if literature_hint else ""),
                "confidence_score": 0.85,
                "limitations": "Computed from user-supplied/literature active-site residue coordinates; confirm box dimensions in viewer.",
                "confirmation_status": "pending_confirmation",
            })

    # 3. Geometric cavity detection when no co-crystallised ligand exists or as supplementary pockets
    atom_coords = np.array(
        [
            a.get_coord()
            for r in chain
            if r.id[0] == " "
            for a in r.get_atoms()
            if (a.element or "").strip().upper() != "H"
        ],
        dtype=float,
    )
    if atom_coords.size > 0 and not candidates:
        candidates.extend(_detect_geometric_pockets(atom_coords, list(chain), chain.id))

    return candidates


def _detect_geometric_pockets(
    atom_coords: np.ndarray,
    residues: list[Any],
    chain_id: str,
) -> list[dict[str, Any]]:
    tree = cKDTree(atom_coords)
    mins = np.min(atom_coords, axis=0) - 2.0
    maxs = np.max(atom_coords, axis=0) + 2.0
    step = 2.5
    xs = np.arange(mins[0], maxs[0], step)
    ys = np.arange(mins[1], maxs[1], step)
    zs = np.arange(mins[2], maxs[2], step)
    # Cap grid density for large proteins to keep detection fast
    if len(xs) * len(ys) * len(zs) > 120_000:
        step = 3.5
        xs = np.arange(mins[0], maxs[0], step)
        ys = np.arange(mins[1], maxs[1], step)
        zs = np.arange(mins[2], maxs[2], step)

    grid = np.stack(np.meshgrid(xs, ys, zs, indexing="ij"), axis=-1).reshape(-1, 3)
    nearest_dist, _ = tree.query(grid, k=1)
    # Candidate solvent-accessible cavity points: outside steric clash (>2.8 A) and near surface (<5.5 A)
    cavity_mask = (nearest_dist >= 2.8) & (nearest_dist <= 5.5)
    cavity_pts = grid[cavity_mask]
    if len(cavity_pts) == 0:
        raise ValueError("No solvent-accessible cavities found on receptor surface")

    # Score buriedness by neighbor count within 8.5 A
    buried_counts = np.array([len(tree.query_ball_point(pt, r=8.5)) for pt in cavity_pts])
    # Select top buried points and greedily cluster within 9.0 A
    order = np.argsort(-buried_counts)
    pockets: list[dict[str, Any]] = []
    used = np.zeros(len(cavity_pts), dtype=bool)
    for idx in order:
        if used[idx] or buried_counts[idx] < 18:
            continue
        seed = cavity_pts[idx]
        dists = np.linalg.norm(cavity_pts - seed, axis=1)
        cluster_mask = dists <= 8.5
        used |= cluster_mask
        cluster_pts = cavity_pts[cluster_mask]
        if len(cluster_pts) < 4:
            continue
        center = np.mean(cluster_pts, axis=0)
        span = np.max(cluster_pts, axis=0) - np.min(cluster_pts, axis=0)
        size = np.maximum(span + 8.0, 20.0)
        pocket_residues = []
        for res in residues:
            if res.id[0] != " ":
                continue
            rcoords = np.array([a.get_coord() for a in res.get_atoms()], dtype=float)
            if rcoords.size == 0:
                continue
            md = float(np.min(np.linalg.norm(rcoords - center, axis=1)))
            if md <= 6.5:
                pocket_residues.append({
                    "chain": chain_id,
                    "resname": res.get_resname().strip(),
                    "resseq": int(res.id[1]),
                    "min_distance_angstrom": round(md, 2),
                })
        pocket_residues.sort(key=lambda r: r["min_distance_angstrom"])
        pockets.append({
            "chain_id": chain_id,
            "center_x": round(float(center[0]), 3),
            "center_y": round(float(center[1]), 3),
            "center_z": round(float(center[2]), 3),
            "size_x": round(float(min(size[0], 32.0)), 2),
            "size_y": round(float(min(size[1], 32.0)), 2),
            "size_z": round(float(min(size[2], 32.0)), 2),
            "residues": pocket_residues[:25],
            "identification_method": "computational_geometric_cavity_detection",
            "confidence_score": 0.62,
            "limitations": (
                "Predicted purely from protein surface geometry (no co-crystallised ligand). "
                "User confirmation is required before molecular docking."
            ),
            "confirmation_status": "pending_confirmation",
        })
        if len(pockets) >= 3:
            break

    if not pockets:
        raise ValueError("Computational pocket detection could not identify a buried pocket with confidence")
    return pockets


def verify_search_box_covers_pocket(
    raw_bytes: bytes,
    structure_format: str,
    binding_site: dict[str, Any],
) -> dict[str, Any]:
    """Check whether the confirmed docking search box covers the pocket residues."""
    residues = binding_site.get("residues") or []
    if not residues or structure_format == "pdbqt":
        return {"covered_ratio": 1.0, "checked_residues": 0, "uncovered_residues": []}

    structure = _load_structure(raw_bytes, structure_format)
    model = next(structure.get_models())
    cx = float(binding_site["center_x"])
    cy = float(binding_site["center_y"])
    cz = float(binding_site["center_z"])
    hx = float(binding_site["size_x"]) / 2.0
    hy = float(binding_site["size_y"]) / 2.0
    hz = float(binding_site["size_z"]) / 2.0

    checked = 0
    covered = 0
    uncovered: list[str] = []
    for rinfo in residues[:15]:
        cid = rinfo.get("chain") or binding_site.get("chain_id")
        resseq = int(rinfo["resseq"])
        if cid not in model:
            continue
        chain = model[cid]
        res_key = (" ", resseq, " ")
        if res_key not in chain:
            continue
        checked += 1
        pts = np.array([a.get_coord() for a in chain[res_key].get_atoms()], dtype=float)
        inside = np.any(
            (np.abs(pts[:, 0] - cx) <= hx)
            & (np.abs(pts[:, 1] - cy) <= hy)
            & (np.abs(pts[:, 2] - cz) <= hz)
        )
        if inside:
            covered += 1
        else:
            uncovered.append(f"{cid}:{rinfo.get('resname', '')}{resseq}")

    ratio = (covered / checked) if checked > 0 else 1.0
    return {
        "covered_ratio": round(ratio, 3),
        "checked_residues": checked,
        "uncovered_residues": uncovered,
    }
