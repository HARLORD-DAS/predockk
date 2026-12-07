from dataclasses import dataclass
from typing import Any, Optional

import httpx
import rdkit
from meeko import MoleculePreparation, PDBQTWriterLegacy
from rdkit import Chem
from rdkit.Chem import AllChem, Crippen, Descriptors, Lipinski, QED, rdMolDescriptors
from rdkit.Chem.Draw import rdMolDraw2D

from app.utils.retry import retry_async

ALLOWED_LIGAND_EXTENSIONS = {".sdf", ".mol", ".smi", ".smiles"}


@dataclass
class PreparedLigandResult:
    ligand_name: str
    canonical_smiles: str
    molecular_formula: str
    molecular_weight: float
    descriptors: dict[str, Any]
    sdf_text: str
    pdbqt_text: str
    validation_status: str


def compute_rdkit_descriptors(mol: Chem.Mol) -> dict[str, Any]:
    mw = float(Descriptors.MolWt(mol))
    clogp = float(Crippen.MolLogP(mol))
    hbd = int(Lipinski.NumHDonors(mol))
    hba = int(Lipinski.NumHAcceptors(mol))
    tpsa = float(rdMolDescriptors.CalcTPSA(mol))
    rot_bonds = int(Lipinski.NumRotatableBonds(mol))
    rings = int(rdMolDescriptors.CalcNumRings(mol))
    aromatic_rings = int(rdMolDescriptors.CalcNumAromaticRings(mol))
    qed_score = float(QED.qed(mol))
    lipinski_violations = int(mw > 500) + int(clogp > 5) + int(hbd > 5) + int(hba > 10)
    return {
        "molecular_formula": rdMolDescriptors.CalcMolFormula(mol),
        "molecular_weight": round(mw, 3),
        "clogp": round(clogp, 3),
        "hbd": hbd,
        "hba": hba,
        "tpsa": round(tpsa, 2),
        "rotatable_bonds": rot_bonds,
        "ring_count": rings,
        "aromatic_rings": aromatic_rings,
        "qed": round(qed_score, 4),
        "lipinski_violations": lipinski_violations,
        "inchikey": Chem.MolToInchiKey(mol),
        "rdkit_version": rdkit.__version__,
    }


def _embed_3d_and_prepare_pdbqt(mol: Chem.Mol) -> tuple[Chem.Mol, str]:
    mol_h = Chem.AddHs(mol, addCoords=True)
    # Generate 3D coordinates if missing or 2D
    needs_3d = mol_h.GetNumConformers() == 0
    if not needs_3d:
        conf = mol_h.GetConformer()
        zs = [abs(conf.GetAtomPosition(i).z) for i in range(mol_h.GetNumAtoms())]
        needs_3d = max(zs, default=0.0) < 1e-4

    if needs_3d:
        params = AllChem.ETKDGv3()
        params.randomSeed = 42
        status_code = AllChem.EmbedMolecule(mol_h, params)
        if status_code != 0:
            status_code = AllChem.EmbedMolecule(mol_h, useRandomCoords=True, randomSeed=42)
        if status_code != 0:
            raise ValueError("RDKit 3D conformer embedding failed for ligand")
        try:
            AllChem.MMFFOptimizeMolecule(mol_h, maxIters=300)
        except Exception:
            try:
                AllChem.UFFOptimizeMolecule(mol_h, maxIters=300)
            except Exception:
                pass

    prep = MoleculePreparation()
    molsetups = prep.prepare(mol_h)
    if not molsetups:
        raise ValueError("Meeko failed to initialize ligand preparation setup")
    pdbqt_str, is_ok, err_msg = PDBQTWriterLegacy.write_string(molsetups[0])
    if not is_ok or not pdbqt_str:
        raise ValueError(f"Meeko PDBQT conversion failed: {err_msg}")
    return mol_h, pdbqt_str


def validate_and_prepare_ligand(
    ligand_name: str,
    smiles: Optional[str] = None,
    file_bytes: Optional[bytes] = None,
    filename: Optional[str] = None,
) -> PreparedLigandResult:
    mol: Optional[Chem.Mol] = None
    if smiles and smiles.strip():
        mol = Chem.MolFromSmiles(smiles.strip())
        if mol is None:
            raise ValueError("Invalid SMILES string")
    elif file_bytes is not None and filename:
        lower = filename.lower()
        ext = "." + lower.rsplit(".", 1)[-1] if "." in lower else ""
        if ext not in ALLOWED_LIGAND_EXTENSIONS:
            raise ValueError(f"Unsupported ligand format '{ext}'. Allowed: .sdf, .mol, .smi, .smiles")
        text = file_bytes.decode("utf-8", errors="replace")
        if ext == ".sdf":
            suppl = Chem.SDMolSupplier()
            suppl.SetData(text)
            for candidate in suppl:
                if candidate is not None:
                    mol = candidate
                    break
        elif ext == ".mol":
            mol = Chem.MolFromMolBlock(text, sanitize=True, removeHs=False)
        else:
            first_line = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
            tok = first_line.split()[0] if first_line else ""
            mol = Chem.MolFromSmiles(tok)
        if mol is None:
            raise ValueError(f"Failed to parse valid chemical structure from {filename}")
    else:
        raise ValueError("Provide either a SMILES string or a ligand file (.sdf/.mol/.smi)")

    # Keep largest organic fragment if salt/counterion is present
    frags = Chem.GetMolFrags(mol, asMols=True, sanitizeFrags=True)
    if len(frags) > 1:
        mol = max(frags, key=lambda m: m.GetNumHeavyAtoms())

    canonical_smiles = Chem.MolToSmiles(mol, isomericSmiles=True)
    descriptors = compute_rdkit_descriptors(mol)
    mol_3d, pdbqt_text = _embed_3d_and_prepare_pdbqt(mol)
    sdf_text = Chem.MolToMolBlock(mol_3d)

    return PreparedLigandResult(
        ligand_name=ligand_name.strip() or descriptors["inchikey"],
        canonical_smiles=canonical_smiles,
        molecular_formula=descriptors["molecular_formula"],
        molecular_weight=descriptors["molecular_weight"],
        descriptors=descriptors,
        sdf_text=sdf_text,
        pdbqt_text=pdbqt_text,
        validation_status="validated",
    )


def render_smiles_svg(smiles: str, width: int = 280, height: int = 190) -> str:
    mol = Chem.MolFromSmiles(smiles.strip())
    if mol is None:
        raise ValueError("Invalid SMILES string for SVG rendering")
    AllChem.Compute2DCoords(mol)
    drawer = rdMolDraw2D.MolDraw2DSVG(width, height)
    opts = drawer.drawOptions()
    opts.clearBackground = False
    drawer.DrawMolecule(mol)
    drawer.FinishDrawing()
    return drawer.GetDrawingText()


async def search_pubchem_compounds(query: str, limit: int = 8) -> list[dict[str, Any]]:
    q = query.strip()
    if not q:
        return []

    async def _fetch() -> list[dict[str, Any]]:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(
                f"https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/name/{q}/cids/JSON"
            )
            if resp.status_code == 404:
                return []
            resp.raise_for_status()
            cids = resp.json().get("IdentifierList", {}).get("CID", [])[:limit]
            if not cids:
                return []
            cid_str = ",".join(str(c) for c in cids)
            prop_url = (
                f"https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/cid/{cid_str}/property/"
                "IUPACName,Title,MolecularFormula,MolecularWeight,CanonicalSMILES,IsomericSMILES/JSON"
            )
            prop_resp = await client.get(prop_url)
            prop_resp.raise_for_status()
            props = prop_resp.json().get("PropertyTable", {}).get("Properties", [])
            results = []
            for item in props:
                results.append({
                    "source": "PubChem",
                    "pubchem_id": str(item.get("CID")),
                    "chembl_id": None,
                    "ligand_name": item.get("Title") or item.get("IUPACName") or f"CID_{item.get('CID')}",
                    "smiles": item.get("IsomericSMILES") or item.get("CanonicalSMILES") or "",
                    "molecular_formula": item.get("MolecularFormula"),
                    "molecular_weight": float(item["MolecularWeight"]) if item.get("MolecularWeight") else None,
                })
            return results

    try:
        return await retry_async(_fetch, attempts=3, base_delay_sec=0.4)
    except Exception:
        return []


async def search_chembl_compounds(query: str, limit: int = 8) -> list[dict[str, Any]]:
    q = query.strip()
    if not q:
        return []

    async def _fetch() -> list[dict[str, Any]]:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(
                "https://www.ebi.ac.uk/chembl/api/data/molecule/search.json",
                params={"q": q, "limit": limit},
            )
            resp.raise_for_status()
            molecules = resp.json().get("molecules", [])
            results = []
            for m in molecules:
                structs = m.get("molecule_structures") or {}
                props = m.get("molecule_properties") or {}
                smiles = structs.get("canonical_smiles")
                if not smiles:
                    continue
                mw_raw = props.get("full_mwt") or props.get("mw_freebase")
                results.append({
                    "source": "ChEMBL",
                    "pubchem_id": None,
                    "chembl_id": m.get("molecule_chembl_id"),
                    "ligand_name": m.get("pref_name") or m.get("molecule_chembl_id"),
                    "smiles": smiles,
                    "molecular_formula": props.get("full_molformula"),
                    "molecular_weight": float(mw_raw) if mw_raw else None,
                })
            return results

    try:
        return await retry_async(_fetch, attempts=3, base_delay_sec=0.4)
    except Exception:
        return []
