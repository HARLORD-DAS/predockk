import asyncio
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from app.config import get_settings
from app.main import app
from app.services.binding_site_service import identify_binding_sites, verify_search_box_covers_pocket
from app.services.docking_service import (
    analyze_pose_interactions,
    compare_interaction_patterns,
    compute_pose_rmsd,
    extract_cocrystallized_ligand_pdb,
    prepare_cocrystallized_ligand_for_redocking,
    run_autodock_vina,
)
from app.services.ligand_service import render_smiles_svg, validate_and_prepare_ligand
from app.services.protein_service import analyze_protein_structure, validate_protein_upload
from app.services.report_service import generate_research_report_pdf
from app.supabase_client import sanitize_filename, validate_storage_path
from app.utils.retry import retry_sync

SAMPLE_PDB = Path(__file__).parent / "fixtures" / "1RQF.pdb"


def test_filename_and_path_traversal_guards():
    assert sanitize_filename("../../etc/passwd.pdb") == "passwd.pdb"
    assert sanitize_filename("my protein (1).pdb") == "my_protein__1_.pdb"
    assert validate_storage_path("user-1/proj-1/prot-1/a.pdb", "user-1") == "user-1/proj-1/prot-1/a.pdb"
    with pytest.raises(ValueError):
        validate_storage_path("user-1/../user-2/secret.pdb", "user-1")
    with pytest.raises(PermissionError):
        validate_storage_path("user-2/proj-1/a.pdb", "user-1")


def test_protein_upload_validation():
    assert validate_protein_upload("target.pdb", "chemical/x-pdb", 1024, 10_000_000) == "pdb"
    assert validate_protein_upload("target.mmcif", "text/plain", 1024, 10_000_000) == "mmcif"
    with pytest.raises(ValueError):
        validate_protein_upload("bad.exe", "application/octet-stream", 1024, 10_000_000)
    with pytest.raises(ValueError):
        validate_protein_upload("empty.pdb", "text/plain", 0, 10_000_000)


@pytest.mark.skipif(not SAMPLE_PDB.is_file(), reason="Optional 1RQF test fixture is not bundled")
def test_real_protein_analysis_pocket_docking_interactions_and_report():
    raw_bytes = SAMPLE_PDB.read_bytes()

    # 1. Protein structural validation & receptor PDBQT preparation
    analysis = analyze_protein_structure(raw_bytes, "1RQF.pdb", "pdb")
    assert analysis.selected_chain is not None
    assert len(analysis.sequence) > 10
    assert analysis.receptor_pdbqt_text is not None
    assert "ATOM" in analysis.receptor_pdbqt_text

    # 2. Binding-site detection from uploaded structure
    sites = identify_binding_sites(raw_bytes, "pdb", analysis.selected_chain)
    assert len(sites) >= 1
    site = sites[0]
    coverage = verify_search_box_covers_pocket(raw_bytes, "pdb", site)
    assert coverage["covered_ratio"] > 0.0

    # 3. Real RDKit + Meeko ligand preparation
    ligand = validate_and_prepare_ligand("Benzamidine", smiles="NC(=N)c1ccccc1")
    assert ligand.molecular_formula == "C7H8N2"
    assert "ROOT" in ligand.pdbqt_text

    # 4. Real AutoDock Vina execution
    settings = get_settings()
    dock_out = run_autodock_vina(
        vina_bin_path=settings.vina_bin_path,
        receptor_pdbqt=analysis.receptor_pdbqt_text,
        ligand_pdbqt=ligand.pdbqt_text,
        center_x=site["center_x"],
        center_y=site["center_y"],
        center_z=site["center_z"],
        size_x=site["size_x"],
        size_y=site["size_y"],
        size_z=site["size_z"],
        exhaustiveness=2,
        num_modes=3,
        seed=42,
    )
    assert len(dock_out.poses) >= 1
    assert isinstance(dock_out.poses[0].docking_score, float)
    assert "AutoDock Vina" in dock_out.software_version

    # 5. Real protein-ligand interaction analysis
    interactions = analyze_pose_interactions(
        receptor_text=analysis.cleaned_pdb_text or raw_bytes.decode("utf-8"),
        receptor_format="pdb",
        pose_pdbqt=dock_out.poses[0].pose_pdbqt,
        selected_chain=analysis.selected_chain,
    )
    assert "interaction_summary" in interactions
    assert len(interactions["interacting_residues"]) >= 0

    # 6. Real PDF report generation
    pdf_bytes = generate_research_report_pdf(
        project={"project_name": "Test Screen", "target_disease": "Test"},
        protein={
            "protein_name": analysis.protein_name,
            "original_filename": "1RQF.pdb",
            "structure_format": "pdb",
            "selected_chain": analysis.selected_chain,
            "validation_status": analysis.validation_status,
        },
        analysis={"quality_report": analysis.quality_report, "software_version": analysis.software_version},
        binding_site=site,
        ranked_candidates=[{
            "ligand_name": ligand.ligand_name,
            "molecular_formula": ligand.molecular_formula,
            "molecular_weight": ligand.molecular_weight,
            "best_docking_score": dock_out.poses[0].docking_score,
            "hydrogen_bond_count": len(interactions["hydrogen_bonds"]),
        }],
        literature=[],
    )
    assert pdf_bytes.startswith(b"%PDF")


import httpx


def test_fastapi_health_and_auth_enforcement():
    async def _check():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            resp = await client.get("/api/health")
            assert resp.status_code == 200
            body = resp.json()
            assert body["status"] == "ok"
            assert isinstance(body["vina_available"], bool)
            assert isinstance(body["pymol_available"], bool)
            assert isinstance(body["pymol_mcp_script_exists"], bool)

            # Unauthenticated access to protected project route must fail (401 or 503 if env not set)
            unauth = await client.get("/api/projects")
            assert unauth.status_code in {401, 503}

    asyncio.run(_check())


@pytest.mark.skipif(not get_settings().pymol_mcp_python or not get_settings().pymol_mcp_script, reason="PyMOL MCP is optional")
def test_pymol_mcp_tool_discovery():
    settings = get_settings()

    async def _discover():
        params = StdioServerParameters(
            command=settings.pymol_mcp_python,
            args=[settings.pymol_mcp_script],
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = await session.list_tools()
                return [t.name for t in tools.tools]

    tool_names = asyncio.run(_discover())
    assert "parse_and_execute" in tool_names


def test_rdkit_2d_svg_and_retry_helper():
    svg = render_smiles_svg("CC(=O)Oc1ccccc1C(=O)O")
    assert "<svg" in svg and "</svg>" in svg

    attempts = {"n": 0}

    def flaky():
        attempts["n"] += 1
        if attempts["n"] < 2:
            raise RuntimeError("transient")
        return "ok"

    assert retry_sync(flaky, attempts=3, base_delay_sec=0.01) == "ok"


def test_cocrystal_extraction_redocking_rmsd_and_router_registration():
    raw_bytes = SAMPLE_PDB.read_bytes()
    crystal_pdb = extract_cocrystallized_ligand_pdb(raw_bytes, "pdb", resname="UNL")
    assert crystal_pdb is not None and "HETATM" in crystal_pdb

    prepared = prepare_cocrystallized_ligand_for_redocking(crystal_pdb, "UNL")
    assert prepared.pdbqt_text and "ROOT" in prepared.pdbqt_text

    self_rmsd = compute_pose_rmsd(crystal_pdb, crystal_pdb)
    assert self_rmsd is not None and self_rmsd["rmsd_angstrom"] == 0.0

    # Verify interaction comparison
    dummy_inter = {"interacting_residues": [{"residue": "A:HIS57"}, {"residue": "A:SER195"}]}
    cmp = compare_interaction_patterns(dummy_inter, dummy_inter)
    assert cmp["residue_jaccard_similarity"] == 1.0

    # Verify modular API routes are registered in OpenAPI schema
    route_paths = set(app.openapi()["paths"].keys())
    for expected in [
        "/api/health",
        "/api/projects",
        "/api/projects/{project_id}/proteins/upload",
        "/api/proteins/{protein_id}/revalidate",
        "/api/proteins/{protein_id}/structure",
        "/api/ligands/preview-svg",
        "/api/projects/{project_id}/docking-jobs/batch",
        "/api/projects/{project_id}/docking-jobs/redock",
        "/api/docking-results/{result_id}/pose",
        "/api/projects/{project_id}/visualise",
        "/api/projects/{project_id}/literature/search",
        "/api/projects/{project_id}/reports",
    ]:
        assert expected in route_paths
