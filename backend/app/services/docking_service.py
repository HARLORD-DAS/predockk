import io
import re
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

import numpy as np
from Bio.PDB import MMCIFParser, PDBParser
from meeko import MoleculePreparation, PDBQTMolecule, PDBQTWriterLegacy, RDKitMolCreate
from rdkit import Chem
from rdkit.Chem import rdMolAlign

from app.services.ligand_service import PreparedLigandResult, compute_rdkit_descriptors
from app.services.protein_service import COFACTOR_RESNAMES, METAL_ION_RESNAMES, WATER_RESNAMES

VINA_RESULT_RE = re.compile(
    r"REMARK\s+VINA\s+RESULT:\s+(-?\d+(?:\.\d+)?)\s+(\d+(?:\.\d+)?)\s+(\d+(?:\.\d+)?)"
)

CHARGED_POS_RESIDUES = {
    "ARG": {"NH1", "NH2", "NE"},
    "LYS": {"NZ"},
    "HIS": {"ND1", "NE2"},
}
CHARGED_NEG_RESIDUES = {
    "ASP": {"OD1", "OD2"},
    "GLU": {"OE1", "OE2"},
}
AROMATIC_RESIDUES = {
    "PHE": {"CG", "CD1", "CD2", "CE1", "CE2", "CZ"},
    "TYR": {"CG", "CD1", "CD2", "CE1", "CE2", "CZ"},
    "TRP": {"CG", "CD1", "CD2", "NE1", "CE2", "CE3", "CZ2", "CZ3", "CH2"},
    "HIS": {"CG", "ND1", "CD2", "CE1", "NE2"},
}
HYDROPHOBIC_RESIDUES = {"ALA", "VAL", "LEU", "ILE", "MET", "PHE", "TRP", "PRO", "TYR"}


@dataclass
class DockingPoseOutput:
    pose_number: int
    docking_score: float
    rmsd_lb: float
    rmsd_ub: float
    pose_pdbqt: str
    pose_pdb: Optional[str]


@dataclass
class DockingExecutionOutput:
    poses: list[DockingPoseOutput]
    execution_logs: str
    software_version: str
    random_seed: int


def split_vina_poses(output_pdbqt: str) -> list[DockingPoseOutput]:
    poses: list[DockingPoseOutput] = []
    blocks = re.split(r"(?=^MODEL\s+\d+)", output_pdbqt, flags=re.MULTILINE)
    model_blocks = [b.strip() for b in blocks if b.strip().startswith("MODEL")]
    if not model_blocks:
        # Single-model fallback
        match = VINA_RESULT_RE.search(output_pdbqt)
        if not match:
            raise ValueError("Vina output contains no REMARK VINA RESULT docking scores")
        score, lb, ub = float(match.group(1)), float(match.group(2)), float(match.group(3))
        poses.append(
            DockingPoseOutput(
                pose_number=1,
                docking_score=score,
                rmsd_lb=lb,
                rmsd_ub=ub,
                pose_pdbqt=output_pdbqt,
                pose_pdb=pose_pdbqt_to_pdb(output_pdbqt),
            )
        )
        return poses

    for idx, block in enumerate(model_blocks, start=1):
        match = VINA_RESULT_RE.search(block)
        if not match:
            continue
        score, lb, ub = float(match.group(1)), float(match.group(2)), float(match.group(3))
        poses.append(
            DockingPoseOutput(
                pose_number=idx,
                docking_score=score,
                rmsd_lb=lb,
                rmsd_ub=ub,
                pose_pdbqt=block + "\n",
                pose_pdb=pose_pdbqt_to_pdb(block + "\n"),
            )
        )
    if not poses:
        raise ValueError("Failed to extract valid poses from AutoDock Vina output")
    return poses


def pose_pdbqt_to_pdb(pose_pdbqt: str) -> Optional[str]:
    try:
        pmol = PDBQTMolecule(pose_pdbqt, skip_typing=True)
        rdmols = RDKitMolCreate.from_pdbqt_mol(pmol)
        if rdmols and rdmols[0] is not None:
            return Chem.MolToPDBBlock(rdmols[0])
    except Exception:
        pass
    # Fallback: strip PDBQT charge/atom-type suffix while keeping standard PDB columns
    pdb_lines = []
    for line in pose_pdbqt.splitlines():
        if line.startswith(("ATOM  ", "HETATM")):
            pdb_lines.append(line[:66])
    return "\n".join(pdb_lines) + "\n" if pdb_lines else None


def run_autodock_vina(
    vina_bin_path: str,
    receptor_pdbqt: str,
    ligand_pdbqt: str,
    center_x: float,
    center_y: float,
    center_z: float,
    size_x: float,
    size_y: float,
    size_z: float,
    exhaustiveness: int = 8,
    num_modes: int = 9,
    seed: int = 42,
) -> DockingExecutionOutput:
    vina_path = Path(vina_bin_path)
    if not vina_path.exists():
        raise FileNotFoundError(f"AutoDock Vina binary not found at {vina_path}")

    with tempfile.TemporaryDirectory(prefix="predock_vina_") as tmpdir:
        tmp = Path(tmpdir)
        rec_file = tmp / "receptor.pdbqt"
        lig_file = tmp / "ligand.pdbqt"
        out_file = tmp / "out.pdbqt"
        rec_file.write_text(receptor_pdbqt, encoding="utf-8")
        lig_file.write_text(ligand_pdbqt, encoding="utf-8")

        ver_proc = subprocess.run(
            [str(vina_path), "--version"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        software_version = (ver_proc.stdout or ver_proc.stderr or "AutoDock Vina").strip()

        cmd = [
            str(vina_path),
            "--receptor", str(rec_file),
            "--ligand", str(lig_file),
            "--center_x", str(center_x),
            "--center_y", str(center_y),
            "--center_z", str(center_z),
            "--size_x", str(size_x),
            "--size_y", str(size_y),
            "--size_z", str(size_z),
            "--exhaustiveness", str(exhaustiveness),
            "--num_modes", str(num_modes),
            "--seed", str(seed),
            "--out", str(out_file),
        ]
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=300,
            check=False,
        )
        logs = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
        if proc.returncode != 0 or not out_file.exists():
            raise RuntimeError(f"AutoDock Vina execution failed (exit {proc.returncode}): {logs}")

        out_pdbqt = out_file.read_text(encoding="utf-8", errors="replace")
        poses = split_vina_poses(out_pdbqt)
        return DockingExecutionOutput(
            poses=poses,
            execution_logs=logs.strip(),
            software_version=software_version,
            random_seed=seed,
        )


def _parse_pose_atoms(pose_pdbqt: str) -> list[dict[str, Any]]:
    atoms = []
    for line in pose_pdbqt.splitlines():
        if line.startswith(("ATOM  ", "HETATM")):
            ad_type = line[77:79].strip() if len(line) >= 79 else ""
            atom_name = line[12:16].strip()
            element = re.sub(r"[^A-Za-z]", "", ad_type or atom_name)[:2].upper()
            # Normalize AutoDock4 atom types (OA->O, NA->N, SA->S, HD->H, A->C)
            el_norm = {
                "OA": "O", "NA": "N", "SA": "S", "HD": "H", "A": "C",
            }.get(ad_type.upper(), element[:1] if element else "C")
            atoms.append({
                "name": atom_name,
                "ad_type": ad_type.upper(),
                "element": el_norm,
                "coord": np.array([
                    float(line[30:38]),
                    float(line[38:46]),
                    float(line[46:54]),
                ], dtype=float),
            })
    return atoms


def analyze_pose_interactions(
    receptor_text: str,
    receptor_format: str,
    pose_pdbqt: str,
    selected_chain: Optional[str] = None,
) -> dict[str, Any]:
    """
    Compute real 3D geometric & chemical protein-ligand interactions
    (H-bonds, hydrophobic contacts, salt bridges, aromatic pi-stacking)
    directly from the docked pose and receptor coordinates.
    """
    lig_atoms = _parse_pose_atoms(pose_pdbqt)
    lig_heavy = [a for a in lig_atoms if a["element"] != "H"]
    if not lig_heavy:
        raise ValueError("Docked pose contains no heavy atoms for interaction analysis")

    # Parse receptor atoms
    rec_residues: list[dict[str, Any]] = []
    if receptor_format in {"pdb", "cif", "mmcif"}:
        handle = io.StringIO(receptor_text)
        parser = PDBParser(QUIET=True) if receptor_format == "pdb" else MMCIFParser(QUIET=True)
        struct = parser.get_structure("rec", handle)
        model = next(struct.get_models())
        for chain in model:
            if selected_chain and chain.id != selected_chain:
                continue
            for res in chain:
                if res.id[0] != " ":
                    continue
                atoms = []
                for a in res.get_atoms():
                    el = (a.element or "").strip().upper()
                    if el == "H":
                        continue
                    atoms.append({
                        "name": a.get_name().strip(),
                        "element": el,
                        "coord": np.array(a.get_coord(), dtype=float),
                    })
                if atoms:
                    rec_residues.append({
                        "chain": chain.id,
                        "resname": res.get_resname().strip().upper(),
                        "resseq": int(res.id[1]),
                        "atoms": atoms,
                    })
    else:
        # PDBQT receptor fallback parser
        res_map: dict[tuple[str, str, int], list[dict[str, Any]]] = {}
        for line in receptor_text.splitlines():
            if line.startswith("ATOM  "):
                cid = line[21:22].strip() or "A"
                if selected_chain and cid != selected_chain:
                    continue
                rname = line[17:20].strip().upper()
                rseq = int(line[22:26].strip() or 0)
                aname = line[12:16].strip()
                ad_t = line[77:79].strip().upper()
                if ad_t in {"H", "HD"}:
                    continue
                el = {"OA": "O", "NA": "N", "SA": "S", "A": "C"}.get(ad_t, aname[0:1])
                res_map.setdefault((cid, rname, rseq), []).append({
                    "name": aname,
                    "element": el,
                    "coord": np.array([float(line[30:38]), float(line[38:46]), float(line[46:54])], dtype=float),
                })
        for (cid, rname, rseq), atoms in res_map.items():
            rec_residues.append({"chain": cid, "resname": rname, "resseq": rseq, "atoms": atoms})

    hydrogen_bonds: list[dict[str, Any]] = []
    hydrophobic_interactions: list[dict[str, Any]] = []
    salt_bridges: list[dict[str, Any]] = []
    aromatic_interactions: list[dict[str, Any]] = []
    interacting_residues_map: dict[str, dict[str, Any]] = {}

    lig_arom_coords = [a["coord"] for a in lig_heavy if a["ad_type"] == "A"]
    lig_arom_centroid = np.mean(lig_arom_coords, axis=0) if len(lig_arom_coords) >= 5 else None

    for res in rec_residues:
        res_key = f"{res['chain']}:{res['resname']}{res['resseq']}"
        min_res_dist = 999.0
        res_types: set[str] = set()

        for ra in res["atoms"]:
            for la in lig_heavy:
                dist = float(np.linalg.norm(ra["coord"] - la["coord"]))
                if dist < min_res_dist:
                    min_res_dist = dist

                # Hydrogen bond check (N/O/S donor-acceptor <= 3.5 A)
                if dist <= 3.5 and ra["element"] in {"N", "O", "S"} and la["element"] in {"N", "O", "S", "F"}:
                    hydrogen_bonds.append({
                        "residue": res_key,
                        "receptor_atom": ra["name"],
                        "ligand_atom": la["name"],
                        "distance_angstrom": round(dist, 2),
                    })
                    res_types.add("hydrogen_bond")

                # Hydrophobic contact (C-C <= 4.0 A)
                if (
                    dist <= 4.0
                    and res["resname"] in HYDROPHOBIC_RESIDUES
                    and ra["element"] == "C"
                    and la["element"] == "C"
                ):
                    hydrophobic_interactions.append({
                        "residue": res_key,
                        "receptor_atom": ra["name"],
                        "ligand_atom": la["name"],
                        "distance_angstrom": round(dist, 2),
                    })
                    res_types.add("hydrophobic")

                # Salt bridge check (charged residue side-chain atoms <= 5.5 A to ligand N/O/P)
                if dist <= 5.5 and (
                    (res["resname"] in CHARGED_POS_RESIDUES and ra["name"] in CHARGED_POS_RESIDUES[res["resname"]] and la["element"] in {"O", "P", "S"})
                    or (res["resname"] in CHARGED_NEG_RESIDUES and ra["name"] in CHARGED_NEG_RESIDUES[res["resname"]] and la["element"] == "N")
                ):
                    salt_bridges.append({
                        "residue": res_key,
                        "receptor_atom": ra["name"],
                        "ligand_atom": la["name"],
                        "distance_angstrom": round(dist, 2),
                    })
                    res_types.add("salt_bridge")

        # Aromatic pi-stacking check
        if lig_arom_centroid is not None and res["resname"] in AROMATIC_RESIDUES:
            ring_pts = [a["coord"] for a in res["atoms"] if a["name"] in AROMATIC_RESIDUES[res["resname"]]]
            if len(ring_pts) >= 5:
                ring_centroid = np.mean(ring_pts, axis=0)
                centroid_dist = float(np.linalg.norm(ring_centroid - lig_arom_centroid))
                if centroid_dist <= 5.5:
                    aromatic_interactions.append({
                        "residue": res_key,
                        "centroid_distance_angstrom": round(centroid_dist, 2),
                    })
                    res_types.add("aromatic_pi")

        if min_res_dist <= 4.5 or res_types:
            interacting_residues_map[res_key] = {
                "residue": res_key,
                "chain": res["chain"],
                "resname": res["resname"],
                "resseq": res["resseq"],
                "min_distance_angstrom": round(min_res_dist, 2),
                "interaction_types": sorted(res_types) if res_types else ["vdw_contact"],
            }

    interacting_residues = sorted(
        interacting_residues_map.values(),
        key=lambda r: r["min_distance_angstrom"],
    )
    return {
        "interacting_residues": interacting_residues,
        "hydrogen_bonds": hydrogen_bonds[:25],
        "hydrophobic_interactions": hydrophobic_interactions[:25],
        "salt_bridges": salt_bridges[:15],
        "aromatic_interactions": aromatic_interactions[:15],
        "interaction_summary": {
            "total_interacting_residues": len(interacting_residues),
            "hydrogen_bond_count": len(hydrogen_bonds),
            "hydrophobic_contact_count": len(hydrophobic_interactions),
            "salt_bridge_count": len(salt_bridges),
            "aromatic_interaction_count": len(aromatic_interactions),
            "analysis_method": "RDKit/Biopython 3D geometric-chemical contact profiler",
        },
    }


def extract_cocrystallized_ligand_pdb(
    raw_bytes: bytes,
    structure_format: str,
    resname: str,
    chain_id: Optional[str] = None,
) -> Optional[str]:
    """Extract coordinates of a co-crystallised ligand as PDB block for redocking validation."""
    if structure_format not in {"pdb", "cif", "mmcif"}:
        return None
    handle = io.StringIO(raw_bytes.decode("utf-8", errors="replace"))
    parser = PDBParser(QUIET=True) if structure_format == "pdb" else MMCIFParser(QUIET=True)
    struct = parser.get_structure("rec", handle)
    model = next(struct.get_models())
    target_name = resname.strip().upper()
    lines = []
    for ch in model:
        if chain_id and ch.id != chain_id:
            continue
        for res in ch:
            if res.id[0] == " ":
                continue
            rname = res.get_resname().strip().upper()
            if rname == target_name and rname not in WATER_RESNAMES and rname not in METAL_ION_RESNAMES and rname not in COFACTOR_RESNAMES:
                for idx, atom in enumerate(res.get_atoms(), start=1):
                    x, y, z = atom.get_coord()
                    el = (atom.element or "C").strip().upper()
                    lines.append(
                        f"HETATM{idx:5d} {atom.get_name():<4s} {rname:>3s} {ch.id:1s}{res.id[1]:4d}    "
                        f"{x:8.3f}{y:8.3f}{z:8.3f}  1.00  0.00          {el:>2s}"
                    )
                return "\n".join(lines) + "\nEND\n"
    return None


def compute_pose_rmsd(reference_pdb: str, docked_pose_pdb: str) -> Optional[dict[str, Any]]:
    """Compute symmetry-aware heavy-atom RMSD between reference crystal ligand and docked pose."""
    ref_mol = Chem.MolFromPDBBlock(reference_pdb, sanitize=False, removeHs=True)
    dock_mol = Chem.MolFromPDBBlock(docked_pose_pdb, sanitize=False, removeHs=True)
    if ref_mol is None or dock_mol is None:
        return None
    ref_heavy = Chem.RemoveHs(ref_mol, sanitize=False)
    dock_heavy = Chem.RemoveHs(dock_mol, sanitize=False)
    if ref_heavy.GetNumAtoms() != dock_heavy.GetNumAtoms():
        return {
            "rmsd_angstrom": None,
            "note": f"Heavy atom count mismatch (crystal={ref_heavy.GetNumAtoms()}, docked={dock_heavy.GetNumAtoms()})",
        }
    try:
        rmsd = rdMolAlign.CalcRMS(ref_heavy, dock_heavy)
        return {
            "rmsd_angstrom": round(float(rmsd), 3),
            "heavy_atom_count": ref_heavy.GetNumAtoms(),
            "within_2A_threshold": float(rmsd) <= 2.0,
            "method": "RDKit symmetry-aware CalcRMS (no alignment)",
        }
    except Exception as exc:
        return {"rmsd_angstrom": None, "note": f"RMSD calculation failed: {exc}"}


def prepare_cocrystallized_ligand_for_redocking(crystal_pdb: str, resname: str) -> PreparedLigandResult:
    """Prepare an extracted co-crystallised ligand from the uploaded receptor for redocking."""
    mol = Chem.MolFromPDBBlock(crystal_pdb, sanitize=True, removeHs=False)
    if mol is None:
        mol = Chem.MolFromPDBBlock(crystal_pdb, sanitize=False, removeHs=False)
        if mol is None:
            raise ValueError(f"Could not parse co-crystallised ligand '{resname}' with RDKit")
        Chem.SanitizeMol(mol, sanitizeOps=Chem.SanitizeFlags.SANITIZE_ALL ^ Chem.SanitizeFlags.SANITIZE_PROPERTIES)

    mol_h = Chem.AddHs(mol, addCoords=True)
    prep = MoleculePreparation()
    molsetups = prep.prepare(mol_h)
    if not molsetups:
        raise ValueError(f"Meeko failed to prepare co-crystallised ligand '{resname}'")
    pdbqt_str, is_ok, err_msg = PDBQTWriterLegacy.write_string(molsetups[0])
    if not is_ok or not pdbqt_str:
        raise ValueError(f"Meeko PDBQT export failed for '{resname}': {err_msg}")

    mol_clean = Chem.RemoveHs(mol_h, sanitize=False)
    Chem.SanitizeMol(mol_clean)
    descriptors = compute_rdkit_descriptors(mol_clean)
    return PreparedLigandResult(
        ligand_name=resname.strip().upper(),
        canonical_smiles=Chem.MolToSmiles(mol_clean, isomericSmiles=True),
        molecular_formula=descriptors["molecular_formula"],
        molecular_weight=descriptors["molecular_weight"],
        descriptors=descriptors,
        sdf_text=Chem.MolToMolBlock(mol_h),
        pdbqt_text=pdbqt_str,
        validation_status="validated_cocrystal_redock",
    )


def compare_interaction_patterns(
    native_interactions: dict[str, Any],
    redocked_interactions: dict[str, Any],
) -> dict[str, Any]:
    native_res = {r["residue"] for r in native_interactions.get("interacting_residues", [])}
    redock_res = {r["residue"] for r in redocked_interactions.get("interacting_residues", [])}
    shared = sorted(native_res & redock_res)
    union = native_res | redock_res
    jaccard = round(len(shared) / len(union), 3) if union else 0.0
    return {
        "native_residue_count": len(native_res),
        "redocked_residue_count": len(redock_res),
        "shared_residues": shared,
        "residue_jaccard_similarity": jaccard,
    }
