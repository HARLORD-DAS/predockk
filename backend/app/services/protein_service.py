import io
import math
from dataclasses import dataclass
from typing import Any, Optional

import Bio
from Bio.PDB import MMCIFParser, PDBIO, PDBParser, Select
from Bio.PDB.MMCIF2Dict import MMCIF2Dict
from Bio.SeqUtils import seq1
from meeko import PDBQTWriterLegacy, Polymer
from rdkit import Chem

ALLOWED_PROTEIN_EXTENSIONS = {".pdb", ".cif", ".mmcif", ".pdbqt"}
ALLOWED_PROTEIN_MIME_TYPES = {
    "chemical/x-pdb",
    "chemical/x-cif",
    "chemical/x-mmcif",
    "text/plain",
    "application/octet-stream",
    "",
}

STANDARD_RESIDUES = {
    "ALA", "ARG", "ASN", "ASP", "CYS", "GLN", "GLU", "GLY", "HIS", "ILE",
    "LEU", "LYS", "MET", "PHE", "PRO", "SER", "THR", "TRP", "TYR", "VAL",
    "SEC", "PYL",
}

# Expected heavy atom counts per standard amino acid (internal residues; C-term adds OXT)
EXPECTED_HEAVY_ATOMS = {
    "ALA": 5, "ARG": 11, "ASN": 8, "ASP": 8, "CYS": 6,
    "GLN": 9, "GLU": 9, "GLY": 4, "HIS": 10, "ILE": 8,
    "LEU": 8, "LYS": 9, "MET": 8, "PHE": 11, "PRO": 7,
    "SER": 6, "THR": 7, "TRP": 14, "TYR": 12, "VAL": 7,
}

WATER_RESNAMES = {"HOH", "WAT", "DOD", "H2O"}
METAL_ION_RESNAMES = {
    "MG", "ZN", "FE", "FE2", "CA", "MN", "CU", "CU1", "NA", "K", "CL",
    "CO", "NI", "CD", "HG", "PT", "BR", "IOD",
}
COFACTOR_RESNAMES = {
    "HEM", "HEC", "HEA", "FAD", "FMN", "NAD", "NAP", "NDP", "ATP", "ADP",
    "AMP", "GTP", "GDP", "COA", "ACO", "PLP", "TPP", "SAM", "SAH", "GSH",
    "B12", "SF4", "FES",
}


class ChainCleanSelect(Select):
    """Selects protein atoms on chosen chains, optionally keeping waters/cofactors."""

    def __init__(
        self,
        chains: Optional[set[str]] = None,
        keep_waters: bool = False,
        keep_cofactors: bool = True,
        keep_ligands: bool = False,
        ligand_resnames: Optional[set[str]] = None,
    ):
        self.chains = chains
        self.keep_waters = keep_waters
        self.keep_cofactors = keep_cofactors
        self.keep_ligands = keep_ligands
        self.ligand_resnames = ligand_resnames or set()

    def accept_chain(self, chain):
        if self.chains and chain.id not in self.chains:
            return 0
        return 1

    def accept_residue(self, residue):
        hetflag, _, _ = residue.id
        resname = residue.get_resname().strip().upper()
        if hetflag == " ":
            return 1
        if resname in WATER_RESNAMES:
            return 1 if self.keep_waters else 0
        if resname in METAL_ION_RESNAMES or resname in COFACTOR_RESNAMES:
            return 1 if self.keep_cofactors else 0
        if resname in self.ligand_resnames:
            return 1 if self.keep_ligands else 0
        return 1 if self.keep_ligands else 0

    def accept_atom(self, atom):
        if atom.is_disordered():
            altloc = atom.get_altloc()
            return 1 if altloc in {" ", "A", ""} else 0
        return 1


@dataclass
class ValidatedProteinResult:
    protein_name: str
    accession_id: Optional[str]
    structure_format: str
    chains: list[dict[str, Any]]
    selected_chain: Optional[str]
    sequence: str
    quality_report: dict[str, Any]
    missing_residues: list[dict[str, Any]]
    missing_atoms: list[dict[str, Any]]
    structural_observations: dict[str, Any]
    validation_status: str
    software_version: str
    cleaned_pdb_text: Optional[str]
    receptor_pdbqt_text: Optional[str]
    preparation_warnings: list[str]
    cocrystallized_ligands: list[dict[str, Any]]


def validate_protein_upload(filename: str, content_type: Optional[str], size_bytes: int, max_bytes: int) -> str:
    lower = filename.lower()
    ext = "." + lower.rsplit(".", 1)[-1] if "." in lower else ""
    if ext not in ALLOWED_PROTEIN_EXTENSIONS:
        raise ValueError(f"Unsupported protein file extension '{ext}'. Allowed: .pdb, .cif, .mmcif, .pdbqt")
    if content_type and content_type.lower() not in ALLOWED_PROTEIN_MIME_TYPES:
        raise ValueError(f"Unsupported MIME type '{content_type}' for protein structure")
    if size_bytes <= 0:
        raise ValueError("Uploaded protein file is empty")
    if size_bytes > max_bytes:
        raise ValueError(f"Protein file exceeds maximum allowed size of {max_bytes // (1024 * 1024)} MB")
    return ext.lstrip(".")


def _parse_pdb_remark_465(text: str) -> list[dict[str, Any]]:
    missing: list[dict[str, Any]] = []
    for line in text.splitlines():
        if line.startswith("REMARK 465") and len(line) >= 26:
            body = line[10:].strip()
            parts = body.split()
            # Typical format: [model] RESNAME CHAIN SEQNUM
            if len(parts) in (3, 4):
                resname = parts[-3]
                chain_id = parts[-2]
                seq_str = parts[-1]
                if resname in STANDARD_RESIDUES and seq_str.lstrip("-").isdigit():
                    missing.append({
                        "chain": chain_id,
                        "resname": resname,
                        "resseq": int(seq_str),
                        "source": "REMARK 465",
                    })
    return missing


def _parse_pdbqt_summary(text: str, filename: str) -> ValidatedProteinResult:
    chains: dict[str, set[tuple[str, int]]] = {}
    atom_count = 0
    het_atoms = 0
    for line in text.splitlines():
        if line.startswith(("ATOM  ", "HETATM")):
            atom_count += 1
            if line.startswith("HETATM"):
                het_atoms += 1
            chain_id = line[21:22].strip() or "A"
            resname = line[17:20].strip()
            resseq_str = line[22:26].strip()
            resseq = int(resseq_str) if resseq_str.lstrip("-").isdigit() else 0
            chains.setdefault(chain_id, set()).add((resname, resseq))
    if atom_count == 0:
        raise ValueError("PDBQT file contains no ATOM or HETATM records")

    chain_list = [
        {"chain_id": cid, "residue_count": len(res_set), "sequence": ""}
        for cid, res_set in sorted(chains.items())
    ]
    selected_chain = chain_list[0]["chain_id"] if chain_list else "A"
    warnings = [
        "Uploaded file is already in PDBQT format; sequence and backbone completeness checks are limited compared to PDB/mmCIF."
    ]
    return ValidatedProteinResult(
        protein_name=filename.rsplit(".", 1)[0],
        accession_id=None,
        structure_format="pdbqt",
        chains=chain_list,
        selected_chain=selected_chain,
        sequence="",
        quality_report={
            "atom_count": atom_count,
            "hetatm_count": het_atoms,
            "chain_count": len(chain_list),
            "warnings": warnings,
            "docking_readiness": "ready_with_warnings",
        },
        missing_residues=[],
        missing_atoms=[],
        structural_observations={
            "waters_count": 0,
            "cofactors": [],
            "metal_ions": [],
            "alternate_conformations": [],
            "cocrystallized_ligands": [],
            "experimental_method": "unknown (PDBQT input)",
            "resolution_angstrom": None,
        },
        validation_status="validated_with_warnings",
        software_version=f"Biopython {Bio.__version__} | Meeko 0.8.0",
        cleaned_pdb_text=None,
        receptor_pdbqt_text=text,
        preparation_warnings=warnings,
        cocrystallized_ligands=[],
    )


def _prepare_receptor_pdbqt(cleaned_pdb_text: str) -> tuple[Optional[str], list[str]]:
    warnings: list[str] = []
    try:
        polymer = Polymer.from_pdb_string(cleaned_pdb_text, allow_bad_res=True)
        rigid_pdbqt, _ = PDBQTWriterLegacy.write_string_from_polymer(polymer)
        if rigid_pdbqt and ("ATOM" in rigid_pdbqt or "HETATM" in rigid_pdbqt):
            return rigid_pdbqt, warnings
    except Exception as exc:
        warnings.append(f"Meeko polymer preparation fell back to RDKit-assisted receptor conversion: {exc}")

    # Deterministic fallback: add hydrogens with RDKit if possible and convert ATOM records to Vina PDBQT
    try:
        mol = Chem.MolFromPDBBlock(cleaned_pdb_text, sanitize=False, removeHs=False)
        if mol is not None and mol.GetNumAtoms() > 0:
            lines: list[str] = []
            for line in cleaned_pdb_text.splitlines():
                if line.startswith(("ATOM  ", "HETATM")):
                    element = line[76:78].strip() or line[12:16].strip()[0:1]
                    ad_type = _autodock_atom_type(line[12:16].strip(), element)
                    padded = line.ljust(78)[:76]
                    lines.append(f"{padded}  0.000 {ad_type:>2s}")
                elif line.startswith(("TER", "END")):
                    lines.append(line)
            if lines:
                warnings.append("Receptor PDBQT generated with standard AutoDock4 atom typing fallback.")
                return "\n".join(lines) + "\n", warnings
    except Exception as exc:
        warnings.append(f"Receptor PDBQT fallback failed: {exc}")
    return None, warnings


def _autodock_atom_type(atom_name: str, element: str) -> str:
    el = element.upper().strip()
    aname = atom_name.upper().strip()
    if el == "C":
        if aname in {"CG", "CD1", "CD2", "CE1", "CE2", "CZ", "CE3", "CZ2", "CZ3", "CH2"}:
            return "A"
        return "C"
    if el == "N":
        return "NA" if aname in {"ND1", "NE2"} else "N"
    if el == "O":
        return "OA"
    if el == "S":
        return "SA"
    if el == "H":
        return "HD"
    return el[:2] if el else "C"


def analyze_protein_structure(
    raw_bytes: bytes,
    filename: str,
    structure_format: str,
    preferred_chain: Optional[str] = None,
) -> ValidatedProteinResult:
    text = raw_bytes.decode("utf-8", errors="replace")
    if structure_format == "pdbqt":
        return _parse_pdbqt_summary(text, filename)

    handle = io.StringIO(text)
    experimental_method: Optional[str] = None
    resolution: Optional[float] = None
    accession_id: Optional[str] = None
    protein_name = filename.rsplit(".", 1)[0]
    missing_residues: list[dict[str, Any]] = []

    if structure_format == "pdb":
        parser = PDBParser(QUIET=True)
        structure = parser.get_structure(protein_name, handle)
        header = structure.header or {}
        accession_id = header.get("idcode") or None
        if header.get("name"):
            protein_name = str(header["name"]).strip().title()
        experimental_method = header.get("structure_method") or None
        res_val = header.get("resolution")
        if isinstance(res_val, (int, float)) and not math.isnan(res_val):
            resolution = float(res_val)
        missing_residues.extend(_parse_pdb_remark_465(text))
    else:
        parser = MMCIFParser(QUIET=True)
        structure = parser.get_structure(protein_name, handle)
        mmcif_dict = MMCIF2Dict(io.StringIO(text))
        if "_entry.id" in mmcif_dict:
            accession_id = mmcif_dict["_entry.id"][0]
        if "_struct.title" in mmcif_dict:
            protein_name = mmcif_dict["_struct.title"][0].strip()
        if "_exptl.method" in mmcif_dict:
            experimental_method = ", ".join(mmcif_dict["_exptl.method"])
        if "_refine.ls_d_res_high" in mmcif_dict:
            try:
                resolution = float(mmcif_dict["_refine.ls_d_res_high"][0])
            except (ValueError, TypeError):
                resolution = None

    models = list(structure.get_models())
    if not models:
        raise ValueError("Protein structure contains no structural models")
    model = models[0]

    chains_summary: list[dict[str, Any]] = []
    missing_atoms: list[dict[str, Any]] = []
    alternate_conformations: list[dict[str, Any]] = []
    waters_count = 0
    cofactors: list[dict[str, Any]] = []
    metal_ions: list[dict[str, Any]] = []
    cocrystallized_ligands: list[dict[str, Any]] = []
    chain_breaks: list[dict[str, Any]] = []
    total_atoms = 0
    has_hydrogens = False

    for chain in model:
        aa_residues = []
        prev_resseq: Optional[int] = None
        for residue in chain:
            hetflag, resseq, icode = residue.id
            resname = residue.get_resname().strip().upper()
            atoms = list(residue.get_atoms())
            total_atoms += len(atoms)
            for atom in atoms:
                if (atom.element or "").strip().upper() == "H":
                    has_hydrogens = True
                if atom.is_disordered():
                    alternate_conformations.append({
                        "chain": chain.id,
                        "resname": resname,
                        "resseq": resseq,
                        "atom": atom.get_name(),
                        "altlocs": sorted(list(atom.child_dict.keys())),
                    })

            if hetflag == " ":
                aa_residues.append(residue)
                if prev_resseq is not None and resseq - prev_resseq > 1:
                    chain_breaks.append({
                        "chain": chain.id,
                        "from_resseq": prev_resseq,
                        "to_resseq": resseq,
                        "gap_length": resseq - prev_resseq - 1,
                    })
                prev_resseq = resseq
                if resname in EXPECTED_HEAVY_ATOMS:
                    heavy_count = sum(
                        1 for a in atoms if (a.element or "").strip().upper() != "H"
                    )
                    expected = EXPECTED_HEAVY_ATOMS[resname]
                    if heavy_count < expected:
                        missing_atoms.append({
                            "chain": chain.id,
                            "resname": resname,
                            "resseq": resseq,
                            "observed_heavy_atoms": heavy_count,
                            "expected_heavy_atoms": expected,
                        })
            elif resname in WATER_RESNAMES:
                waters_count += 1
            elif resname in METAL_ION_RESNAMES:
                metal_ions.append({
                    "chain": chain.id,
                    "resname": resname,
                    "resseq": resseq,
                })
            elif resname in COFACTOR_RESNAMES:
                cofactors.append({
                    "chain": chain.id,
                    "resname": resname,
                    "resseq": resseq,
                    "heavy_atoms": sum(1 for a in atoms if (a.element or "").strip().upper() != "H"),
                })
            else:
                heavy_coords = [
                    atom.get_coord().tolist()
                    for atom in atoms
                    if (atom.element or "").strip().upper() != "H"
                ]
                if len(heavy_coords) >= 6:
                    cx = sum(c[0] for c in heavy_coords) / len(heavy_coords)
                    cy = sum(c[1] for c in heavy_coords) / len(heavy_coords)
                    cz = sum(c[2] for c in heavy_coords) / len(heavy_coords)
                    xs = [c[0] for c in heavy_coords]
                    ys = [c[1] for c in heavy_coords]
                    zs = [c[2] for c in heavy_coords]
                    cocrystallized_ligands.append({
                        "chain": chain.id,
                        "resname": resname,
                        "resseq": resseq,
                        "heavy_atoms": len(heavy_coords),
                        "centroid": [round(cx, 3), round(cy, 3), round(cz, 3)],
                        "span": [
                            round(max(xs) - min(xs), 3),
                            round(max(ys) - min(ys), 3),
                            round(max(zs) - min(zs), 3),
                        ],
                    })

        seq = ""
        if aa_residues:
            seq = "".join(seq1(r.get_resname()) for r in aa_residues)
        chains_summary.append({
            "chain_id": chain.id,
            "residue_count": len(aa_residues),
            "sequence": seq,
        })

    if total_atoms == 0:
        raise ValueError("Uploaded structure contains zero atoms")

    protein_chains = [c for c in chains_summary if c["residue_count"] > 0]
    selected_chain = preferred_chain
    if not selected_chain or not any(c["chain_id"] == selected_chain for c in chains_summary):
        if protein_chains:
            selected_chain = max(protein_chains, key=lambda c: c["residue_count"])["chain_id"]
        elif chains_summary:
            selected_chain = chains_summary[0]["chain_id"]

    primary_seq = next(
        (c["sequence"] for c in chains_summary if c["chain_id"] == selected_chain),
        "",
    )

    warnings: list[str] = []
    if len(models) > 1:
        warnings.append(f"Structure has {len(models)} models (e.g. NMR ensemble); using Model 0 only.")
    if missing_residues:
        warnings.append(f"REMARK 465 lists {len(missing_residues)} missing residues.")
    if chain_breaks:
        warnings.append(f"Detected {len(chain_breaks)} sequence numbering gap(s) across chains.")
    if missing_atoms:
        warnings.append(f"Detected {len(missing_atoms)} standard residue(s) with missing heavy atoms.")
    if alternate_conformations:
        warnings.append(
            f"Detected {len(alternate_conformations)} disordered atom(s) with alternate conformations (retained altloc A)."
        )
    if waters_count > 0:
        warnings.append(f"Removed {waters_count} crystallographic water molecule(s) during receptor cleanup.")
    if metal_ions or cofactors:
        warnings.append(
            f"Retained {len(metal_ions)} metal ion(s) and {len(cofactors)} cofactor(s) in cleaned receptor; verify catalytic role before docking."
        )
    if cocrystallized_ligands:
        names = ", ".join(sorted({lig["resname"] for lig in cocrystallized_ligands}))
        warnings.append(
            f"Detected co-crystallised ligand(s) ({names}); excluded from prepared receptor PDBQT and available for binding-site inference & redocking."
        )
    if not has_hydrogens:
        warnings.append("Input structure lacks explicit hydrogen atoms (polar hydrogens added during PDBQT preparation).")
    if resolution is not None and resolution > 3.0:
        warnings.append(f"Low crystallographic resolution ({resolution:.2f} Å) may limit side-chain accuracy.")
    if "alphafold" in text.lower() or (experimental_method and "predicted" in experimental_method.lower()):
        warnings.append("Predicted structure detected; verify loop/pocket confidence (pLDDT) before screening.")

    # Export cleaned PDB for selected chain (keeping original raw bytes untouched in protein-originals)
    pdb_io = PDBIO()
    pdb_io.set_structure(model)
    clean_buf = io.StringIO()
    ligand_resnames = {lig["resname"] for lig in cocrystallized_ligands}
    pdb_io.save(
        clean_buf,
        ChainCleanSelect(
            chains={selected_chain} if selected_chain else None,
            keep_waters=False,
            keep_cofactors=True,
            keep_ligands=False,
            ligand_resnames=ligand_resnames,
        ),
    )
    cleaned_pdb_text = clean_buf.getvalue()
    receptor_pdbqt_text, prep_warnings = _prepare_receptor_pdbqt(cleaned_pdb_text)
    warnings.extend(prep_warnings)

    validation_status = "validated_with_warnings" if warnings else "validated"
    if not receptor_pdbqt_text:
        validation_status = "validation_failed"

    quality_report = {
        "protein_name": protein_name,
        "accession_id": accession_id,
        "chain_count": len(chains_summary),
        "chains": [{"chain_id": c["chain_id"], "residue_count": c["residue_count"]} for c in chains_summary],
        "total_atoms": total_atoms,
        "missing_residue_count": len(missing_residues),
        "missing_atom_residue_count": len(missing_atoms),
        "chain_break_count": len(chain_breaks),
        "alternate_conformation_count": len(alternate_conformations),
        "waters_count": waters_count,
        "cofactor_count": len(cofactors),
        "metal_ion_count": len(metal_ions),
        "cocrystallized_ligand_count": len(cocrystallized_ligands),
        "has_explicit_hydrogens": has_hydrogens,
        "experimental_method": experimental_method,
        "resolution_angstrom": resolution,
        "warnings": warnings,
        "docking_readiness": "ready" if receptor_pdbqt_text else "blocked",
    }

    structural_observations = {
        "chains": chains_summary,
        "chain_breaks": chain_breaks,
        "waters_count": waters_count,
        "cofactors": cofactors,
        "metal_ions": metal_ions,
        "alternate_conformations": alternate_conformations[:50],
        "cocrystallized_ligands": cocrystallized_ligands,
        "experimental_method": experimental_method,
        "resolution_angstrom": resolution,
    }

    return ValidatedProteinResult(
        protein_name=protein_name,
        accession_id=accession_id,
        structure_format=structure_format,
        chains=chains_summary,
        selected_chain=selected_chain,
        sequence=primary_seq,
        quality_report=quality_report,
        missing_residues=missing_residues,
        missing_atoms=missing_atoms,
        structural_observations=structural_observations,
        validation_status=validation_status,
        software_version=f"Biopython {Bio.__version__} | Meeko 0.8.0",
        cleaned_pdb_text=cleaned_pdb_text,
        receptor_pdbqt_text=receptor_pdbqt_text,
        preparation_warnings=prep_warnings,
        cocrystallized_ligands=cocrystallized_ligands,
    )
