import asyncio
from datetime import datetime, timezone
from typing import Any, Optional

from supabase import Client

from app.config import Settings
from app.services.binding_site_service import (
    identify_binding_sites,
    verify_search_box_covers_pocket,
)
from app.services.docking_service import (
    analyze_pose_interactions,
    compare_interaction_patterns,
    compute_pose_rmsd,
    extract_cocrystallized_ligand_pdb,
    pose_pdbqt_to_pdb,
    prepare_cocrystallized_ligand_for_redocking,
    run_autodock_vina,
)
from app.services.ligand_service import validate_and_prepare_ligand
from app.services.literature_service import search_europe_pmc
from app.services.protein_service import analyze_protein_structure
from app.services.pymol_service import generate_pymol_visualisation
from app.services.report_service import generate_research_report_pdf
from app.supabase_client import (
    create_signed_download_url,
    download_private_bytes,
    log_agent_execution,
    upload_private_bytes,
)


class PreDockOrchestrator:
    """
    Coordinates all specialist agents through structured Supabase-backed workflows.
    Every agent execution is persisted in `agent_executions` for Realtime tracking.
    """

    def __init__(self, admin: Client, settings: Settings):
        self.admin = admin
        self.settings = settings

    def _now(self) -> str:
        return datetime.now(timezone.utc).isoformat()

    def run_protein_analysis_agent(
        self,
        user_id: str,
        project_id: str,
        protein_id: str,
        preferred_chain: Optional[str] = None,
    ) -> dict[str, Any]:
        exec_id = log_agent_execution(
            self.admin,
            project_id=project_id,
            agent_name="Protein Analysis Agent",
            task=f"Validate uploaded protein {protein_id}",
            status_value="running",
            input_metadata={"protein_id": protein_id, "preferred_chain": preferred_chain},
        )
        try:
            prot = (
                self.admin.table("protein_records")
                .select("*")
                .eq("id", protein_id)
                .eq("user_id", user_id)
                .single()
                .execute()
                .data
            )
            raw_bytes = download_private_bytes(self.admin, prot["storage_path"], user_id)
            result = analyze_protein_structure(
                raw_bytes=raw_bytes,
                filename=prot["original_filename"],
                structure_format=prot["structure_format"],
                preferred_chain=preferred_chain,
            )

            processed_path = None
            if result.cleaned_pdb_text:
                processed_path = upload_private_bytes(
                    self.admin,
                    bucket="protein-processed",
                    storage_path=f"{user_id}/{project_id}/{protein_id}/cleaned_v{prot['structure_version']}.pdb",
                    data=result.cleaned_pdb_text.encode("utf-8"),
                    content_type="chemical/x-pdb",
                )

            receptor_pdbqt_path = None
            if result.receptor_pdbqt_text:
                receptor_pdbqt_path = upload_private_bytes(
                    self.admin,
                    bucket="protein-processed",
                    storage_path=f"{user_id}/{project_id}/{protein_id}/receptor_v{prot['structure_version']}.pdbqt",
                    data=result.receptor_pdbqt_text.encode("utf-8"),
                    content_type="text/plain",
                )

            self.admin.table("protein_records").update({
                "protein_name": result.protein_name,
                "accession_id": result.accession_id,
                "sequence": result.sequence,
                "selected_chain": result.selected_chain,
                "validation_status": result.validation_status,
                "processed_storage_path": processed_path,
                "prepared_receptor_path": receptor_pdbqt_path,
            }).eq("id", protein_id).execute()

            analysis_row = self.admin.table("protein_analyses").insert({
                "protein_id": protein_id,
                "quality_report": result.quality_report,
                "missing_residues": result.missing_residues,
                "missing_atoms": result.missing_atoms,
                "structural_observations": result.structural_observations,
                "analysis_status": "completed",
                "software_version": result.software_version,
            }).execute().data[0]

            # Automatically identify candidate binding sites from the actual structure
            sites = identify_binding_sites(
                raw_bytes=raw_bytes,
                structure_format=prot["structure_format"],
                selected_chain=result.selected_chain or "A",
            )
            inserted_sites = []
            for s in sites:
                inserted = self.admin.table("binding_sites").insert({
                    "protein_id": protein_id,
                    **s,
                }).execute().data[0]
                inserted_sites.append(inserted)

            log_agent_execution(
                self.admin,
                project_id=project_id,
                agent_name="Protein Analysis Agent",
                task=f"Validate uploaded protein {protein_id}",
                status_value="completed",
                output_metadata={
                    "analysis_id": analysis_row["id"],
                    "validation_status": result.validation_status,
                    "binding_sites_found": len(inserted_sites),
                },
                execution_id=exec_id,
            )
            return {
                "analysis": analysis_row,
                "binding_sites": inserted_sites,
                "validation_status": result.validation_status,
            }
        except Exception as exc:
            self.admin.table("protein_records").update({
                "validation_status": "validation_failed"
            }).eq("id", protein_id).execute()
            log_agent_execution(
                self.admin,
                project_id=project_id,
                agent_name="Protein Analysis Agent",
                task=f"Validate uploaded protein {protein_id}",
                status_value="failed",
                error_message=str(exc),
                execution_id=exec_id,
            )
            raise

    def run_ligand_screening_agent(
        self,
        user_id: str,
        project_id: str,
        ligand_name: str,
        smiles: Optional[str] = None,
        pubchem_id: Optional[str] = None,
        chembl_id: Optional[str] = None,
        file_bytes: Optional[bytes] = None,
        filename: Optional[str] = None,
    ) -> dict[str, Any]:
        exec_id = log_agent_execution(
            self.admin,
            project_id=project_id,
            agent_name="Ligand Screening Agent",
            task=f"Validate & prepare ligand {ligand_name}",
            status_value="running",
            input_metadata={"ligand_name": ligand_name, "pubchem_id": pubchem_id, "chembl_id": chembl_id},
        )
        try:
            prepared = validate_and_prepare_ligand(
                ligand_name=ligand_name,
                smiles=smiles,
                file_bytes=file_bytes,
                filename=filename,
            )
            row = self.admin.table("ligand_records").insert({
                "project_id": project_id,
                "ligand_name": prepared.ligand_name,
                "pubchem_id": pubchem_id,
                "chembl_id": chembl_id,
                "smiles": prepared.canonical_smiles,
                "molecular_formula": prepared.molecular_formula,
                "molecular_weight": prepared.molecular_weight,
                "descriptors": prepared.descriptors,
                "validation_status": prepared.validation_status,
            }).execute().data[0]
            ligand_id = row["id"]

            orig_data = file_bytes if file_bytes is not None else prepared.sdf_text.encode("utf-8")
            orig_ext = (filename.rsplit(".", 1)[-1].lower() if filename and "." in filename else "sdf")
            orig_path = upload_private_bytes(
                self.admin,
                bucket="ligand-originals",
                storage_path=f"{user_id}/{project_id}/{ligand_id}/original.{orig_ext}",
                data=orig_data,
                content_type="text/plain",
            )
            prep_path = upload_private_bytes(
                self.admin,
                bucket="ligand-prepared",
                storage_path=f"{user_id}/{project_id}/{ligand_id}/ligand.pdbqt",
                data=prepared.pdbqt_text.encode("utf-8"),
                content_type="text/plain",
            )
            updated = (
                self.admin.table("ligand_records")
                .update({"storage_path": orig_path, "prepared_storage_path": prep_path})
                .eq("id", ligand_id)
                .execute()
                .data[0]
            )
            log_agent_execution(
                self.admin,
                project_id=project_id,
                agent_name="Ligand Screening Agent",
                task=f"Validate & prepare ligand {ligand_name}",
                status_value="completed",
                output_metadata={"ligand_id": ligand_id, "molecular_formula": prepared.molecular_formula},
                execution_id=exec_id,
            )
            return updated
        except Exception as exc:
            log_agent_execution(
                self.admin,
                project_id=project_id,
                agent_name="Ligand Screening Agent",
                task=f"Validate & prepare ligand {ligand_name}",
                status_value="failed",
                error_message=str(exc),
                execution_id=exec_id,
            )
            raise

    def run_docking_and_interaction_pipeline(
        self,
        user_id: str,
        docking_job_id: str,
    ) -> None:
        job = self.admin.table("docking_jobs").select("*").eq("id", docking_job_id).single().execute().data
        project_id = job["project_id"]
        dock_exec_id = log_agent_execution(
            self.admin,
            project_id=project_id,
            agent_name="Molecular Docking Agent",
            task=f"Execute AutoDock Vina job {docking_job_id}",
            status_value="running",
            input_metadata={"docking_job_id": docking_job_id},
        )
        try:
            self.admin.table("docking_jobs").update({
                "execution_status": "running",
                "started_at": self._now(),
            }).eq("id", docking_job_id).execute()

            prot = self.admin.table("protein_records").select("*").eq("id", job["protein_id"]).single().execute().data
            lig = self.admin.table("ligand_records").select("*").eq("id", job["ligand_id"]).single().execute().data
            site = self.admin.table("binding_sites").select("*").eq("id", job["binding_site_id"]).single().execute().data

            if site["confirmation_status"] != "confirmed":
                raise ValueError("Binding site must be confirmed by the user before molecular docking")
            if not prot.get("prepared_receptor_path"):
                raise ValueError("Validated receptor PDBQT is missing; re-run protein validation")
            if not lig.get("prepared_storage_path"):
                raise ValueError("Prepared ligand PDBQT is missing; validate ligand first")

            orig_prot_bytes = download_private_bytes(self.admin, prot["storage_path"], user_id)
            coverage = verify_search_box_covers_pocket(orig_prot_bytes, prot["structure_format"], site)

            receptor_pdbqt = download_private_bytes(self.admin, prot["prepared_receptor_path"], user_id).decode("utf-8")
            ligand_pdbqt = download_private_bytes(self.admin, lig["prepared_storage_path"], user_id).decode("utf-8")

            params = job.get("docking_parameters") or {}
            vina_out = run_autodock_vina(
                vina_bin_path=self.settings.vina_bin_path,
                receptor_pdbqt=receptor_pdbqt,
                ligand_pdbqt=ligand_pdbqt,
                center_x=float(site["center_x"]),
                center_y=float(site["center_y"]),
                center_z=float(site["center_z"]),
                size_x=float(site["size_x"]),
                size_y=float(site["size_y"]),
                size_z=float(site["size_z"]),
                exhaustiveness=int(params.get("exhaustiveness", 8)),
                num_modes=int(params.get("num_modes", 9)),
                seed=int(job.get("random_seed") or 42),
            )

            receptor_for_interactions = (
                download_private_bytes(self.admin, prot["processed_storage_path"], user_id).decode("utf-8")
                if prot.get("processed_storage_path")
                else orig_prot_bytes.decode("utf-8", errors="replace")
            )
            interaction_fmt = "pdb" if prot.get("processed_storage_path") else prot["structure_format"]

            # Optional redocking crystal reference check if ligand matches co-crystallized ligand name
            crystal_ref_pdb = extract_cocrystallized_ligand_pdb(
                orig_prot_bytes,
                prot["structure_format"],
                resname=lig["ligand_name"],
                chain_id=prot.get("selected_chain"),
            )

            inter_exec_id = log_agent_execution(
                self.admin,
                project_id=project_id,
                agent_name="Interaction Analysis Agent",
                task=f"Analyze docked poses for job {docking_job_id}",
                status_value="running",
                input_metadata={"pose_count": len(vina_out.poses)},
            )

            for pose in vina_out.poses:
                pose_path = upload_private_bytes(
                    self.admin,
                    bucket="docking-results",
                    storage_path=f"{user_id}/{project_id}/{docking_job_id}/pose_{pose.pose_number}.pdbqt",
                    data=pose.pose_pdbqt.encode("utf-8"),
                    content_type="text/plain",
                )
                rmsd_info: dict[str, Any] = {
                    "vina_rmsd_lb": pose.rmsd_lb,
                    "vina_rmsd_ub": pose.rmsd_ub,
                }
                if crystal_ref_pdb and pose.pose_pdb:
                    redock_rmsd = compute_pose_rmsd(crystal_ref_pdb, pose.pose_pdb)
                    if redock_rmsd:
                        rmsd_info["redocking_rmsd"] = redock_rmsd

                res_row = self.admin.table("docking_results").insert({
                    "docking_job_id": docking_job_id,
                    "docking_score": pose.docking_score,
                    "pose_number": pose.pose_number,
                    "pose_storage_path": pose_path,
                    "rmsd_information": rmsd_info,
                    "execution_metadata": {
                        "software_version": vina_out.software_version,
                        "random_seed": vina_out.random_seed,
                        "pocket_coverage": coverage,
                        "score_type": "computational_autodock_vina_kcal_per_mol",
                    },
                }).execute().data[0]

                interactions = analyze_pose_interactions(
                    receptor_text=receptor_for_interactions,
                    receptor_format=interaction_fmt,
                    pose_pdbqt=pose.pose_pdbqt,
                    selected_chain=prot.get("selected_chain"),
                )
                self.admin.table("interaction_results").insert({
                    "docking_result_id": res_row["id"],
                    **interactions,
                }).execute()

            log_agent_execution(
                self.admin,
                project_id=project_id,
                agent_name="Interaction Analysis Agent",
                task=f"Analyze docked poses for job {docking_job_id}",
                status_value="completed",
                output_metadata={"poses_analyzed": len(vina_out.poses)},
                execution_id=inter_exec_id,
            )

            self.admin.table("docking_jobs").update({
                "execution_status": "completed",
                "software_version": vina_out.software_version,
                "execution_logs": vina_out.execution_logs,
                "completed_at": self._now(),
            }).eq("id", docking_job_id).execute()

            log_agent_execution(
                self.admin,
                project_id=project_id,
                agent_name="Molecular Docking Agent",
                task=f"Execute AutoDock Vina job {docking_job_id}",
                status_value="completed",
                output_metadata={
                    "best_score": vina_out.poses[0].docking_score,
                    "pose_count": len(vina_out.poses),
                },
                execution_id=dock_exec_id,
            )
        except Exception as exc:
            self.admin.table("docking_jobs").update({
                "execution_status": "failed",
                "execution_logs": str(exc),
                "completed_at": self._now(),
            }).eq("id", docking_job_id).execute()
            log_agent_execution(
                self.admin,
                project_id=project_id,
                agent_name="Molecular Docking Agent",
                task=f"Execute AutoDock Vina job {docking_job_id}",
                status_value="failed",
                error_message=str(exc),
                execution_id=dock_exec_id,
            )

    async def run_pymol_visualisation_agent(
        self,
        user_id: str,
        project_id: str,
        protein_id: str,
        docking_result_id: Optional[str] = None,
        binding_site_id: Optional[str] = None,
    ) -> dict[str, Any]:
        exec_id = log_agent_execution(
            self.admin,
            project_id=project_id,
            agent_name="PyMOL Visualisation Agent",
            task=f"Render molecular visualisation for protein {protein_id}",
            status_value="running",
            input_metadata={"protein_id": protein_id, "docking_result_id": docking_result_id},
        )
        try:
            prot = self.admin.table("protein_records").select("*").eq("id", protein_id).single().execute().data
            rec_path = prot.get("processed_storage_path") or prot["storage_path"]
            rec_ext = "pdb" if prot.get("processed_storage_path") else prot["structure_format"]
            rec_text = download_private_bytes(self.admin, rec_path, user_id).decode("utf-8", errors="replace")

            pose_pdb_text = None
            interacting_residues: list[dict[str, Any]] = []
            if docking_result_id:
                dres = self.admin.table("docking_results").select("*").eq("id", docking_result_id).single().execute().data
                pose_pdbqt = download_private_bytes(self.admin, dres["pose_storage_path"], user_id).decode("utf-8")
                pose_pdb_text = pose_pdbqt_to_pdb(pose_pdbqt)
                inter_rows = (
                    self.admin.table("interaction_results")
                    .select("*")
                    .eq("docking_result_id", docking_result_id)
                    .execute()
                    .data
                )
                if inter_rows:
                    interacting_residues = inter_rows[0].get("interacting_residues") or []

            binding_site = None
            if binding_site_id:
                binding_site = self.admin.table("binding_sites").select("*").eq("id", binding_site_id).single().execute().data

            vis_out = await generate_pymol_visualisation(
                pymol_mcp_python=self.settings.pymol_mcp_python,
                pymol_mcp_script=self.settings.pymol_mcp_script,
                pymol_bin_path=self.settings.pymol_bin_path,
                pymol_socket_host=self.settings.pymol_socket_host,
                pymol_socket_port=self.settings.pymol_socket_port,
                receptor_text=rec_text,
                receptor_ext=rec_ext,
                pose_pdb_text=pose_pdb_text,
                interacting_residues=interacting_residues,
                binding_site=binding_site,
            )

            ts = int(datetime.now(timezone.utc).timestamp())
            image_path = None
            session_path = None
            if vis_out.get("png_bytes"):
                image_path = upload_private_bytes(
                    self.admin,
                    bucket="visualisations",
                    storage_path=f"{user_id}/{project_id}/{protein_id}/view_{ts}.png",
                    data=vis_out["png_bytes"],
                    content_type="image/png",
                )
            if vis_out.get("pse_bytes"):
                session_path = upload_private_bytes(
                    self.admin,
                    bucket="visualisations",
                    storage_path=f"{user_id}/{project_id}/{protein_id}/session_{ts}.pse",
                    data=vis_out["pse_bytes"],
                    content_type="application/octet-stream",
                )

            vis_row = self.admin.table("pymol_visualisations").insert({
                "project_id": project_id,
                "protein_id": protein_id,
                "docking_result_id": docking_result_id,
                "image_storage_path": image_path,
                "session_storage_path": session_path,
                "visualisation_metadata": {
                    "mode": vis_out["mode"],
                    "commands": vis_out["commands"],
                },
            }).execute().data[0]

            if image_path:
                vis_row["image_signed_url"] = create_signed_download_url(self.admin, image_path, user_id)

            log_agent_execution(
                self.admin,
                project_id=project_id,
                agent_name="PyMOL Visualisation Agent",
                task=f"Render molecular visualisation for protein {protein_id}",
                status_value="completed",
                output_metadata={"visualisation_id": vis_row["id"], "mode": vis_out["mode"]},
                execution_id=exec_id,
            )
            return vis_row
        except Exception as exc:
            log_agent_execution(
                self.admin,
                project_id=project_id,
                agent_name="PyMOL Visualisation Agent",
                task=f"Render molecular visualisation for protein {protein_id}",
                status_value="failed",
                error_message=str(exc),
                execution_id=exec_id,
            )
            raise

    async def run_literature_research_agent(self, project_id: str, query: str, limit: int = 8) -> list[dict[str, Any]]:
        exec_id = log_agent_execution(
            self.admin,
            project_id=project_id,
            agent_name="Literature Research Agent",
            task=f"Search scientific literature for '{query}'",
            status_value="running",
            input_metadata={"query": query, "limit": limit},
        )
        try:
            papers = await search_europe_pmc(query, limit=limit)
            inserted = []
            for p in papers:
                row = self.admin.table("literature_references").insert({
                    "project_id": project_id,
                    **p,
                }).execute().data[0]
                inserted.append(row)
            log_agent_execution(
                self.admin,
                project_id=project_id,
                agent_name="Literature Research Agent",
                task=f"Search scientific literature for '{query}'",
                status_value="completed",
                output_metadata={"references_stored": len(inserted)},
                execution_id=exec_id,
            )
            return inserted
        except Exception as exc:
            log_agent_execution(
                self.admin,
                project_id=project_id,
                agent_name="Literature Research Agent",
                task=f"Search scientific literature for '{query}'",
                status_value="failed",
                error_message=str(exc),
                execution_id=exec_id,
            )
            raise

    def run_validation_and_reporting_agent(self, user_id: str, project_id: str, report_title: str) -> dict[str, Any]:
        exec_id = log_agent_execution(
            self.admin,
            project_id=project_id,
            agent_name="Validation and Reporting Agent",
            task=f"Generate research report '{report_title}'",
            status_value="running",
        )
        try:
            project = self.admin.table("research_projects").select("*").eq("id", project_id).single().execute().data
            proteins = self.admin.table("protein_records").select("*").eq("project_id", project_id).order("created_at", desc=True).execute().data
            protein = proteins[0] if proteins else None
            analysis = None
            binding_site = None
            if protein:
                analyses = self.admin.table("protein_analyses").select("*").eq("protein_id", protein["id"]).order("created_at", desc=True).execute().data
                analysis = analyses[0] if analyses else None
                sites = self.admin.table("binding_sites").select("*").eq("protein_id", protein["id"]).execute().data
                binding_site = next((s for s in sites if s["confirmation_status"] == "confirmed"), sites[0] if sites else None)

            jobs = self.admin.table("docking_jobs").select("*").eq("project_id", project_id).eq("execution_status", "completed").execute().data
            ligands = {l["id"]: l for l in self.admin.table("ligand_records").select("*").eq("project_id", project_id).execute().data}
            ranked_candidates = []
            for j in jobs:
                results = self.admin.table("docking_results").select("*").eq("docking_job_id", j["id"]).order("docking_score").execute().data
                if not results:
                    continue
                best = results[0]
                inter = self.admin.table("interaction_results").select("*").eq("docking_result_id", best["id"]).execute().data
                hb_count = len((inter[0].get("hydrogen_bonds") or [])) if inter else 0
                lig = ligands.get(j["ligand_id"], {})
                ranked_candidates.append({
                    "ligand_id": j["ligand_id"],
                    "ligand_name": lig.get("ligand_name", "Unknown"),
                    "molecular_formula": lig.get("molecular_formula", ""),
                    "molecular_weight": lig.get("molecular_weight", ""),
                    "best_docking_score": best["docking_score"],
                    "hydrogen_bond_count": hb_count,
                })
            ranked_candidates.sort(key=lambda c: c["best_docking_score"])
            literature = self.admin.table("literature_references").select("*").eq("project_id", project_id).execute().data

            pdf_bytes = generate_research_report_pdf(
                project=project,
                protein=protein,
                analysis=analysis,
                binding_site=binding_site,
                ranked_candidates=ranked_candidates,
                literature=literature,
            )
            ts = int(datetime.now(timezone.utc).timestamp())
            storage_path = upload_private_bytes(
                self.admin,
                bucket="research-reports",
                storage_path=f"{user_id}/{project_id}/report_{ts}.pdf",
                data=pdf_bytes,
                content_type="application/pdf",
            )
            report_row = self.admin.table("research_reports").insert({
                "project_id": project_id,
                "report_title": report_title,
                "storage_path": storage_path,
                "report_metadata": {
                    "ranked_candidate_count": len(ranked_candidates),
                    "literature_count": len(literature),
                    "disclaimer": "Computational docking scores are not experimental affinities.",
                },
            }).execute().data[0]
            report_row["signed_url"] = create_signed_download_url(self.admin, storage_path, user_id)

            log_agent_execution(
                self.admin,
                project_id=project_id,
                agent_name="Validation and Reporting Agent",
                task=f"Generate research report '{report_title}'",
                status_value="completed",
                output_metadata={"report_id": report_row["id"]},
                execution_id=exec_id,
            )
            return report_row
        except Exception as exc:
            log_agent_execution(
                self.admin,
                project_id=project_id,
                agent_name="Validation and Reporting Agent",
                task=f"Generate research report '{report_title}'",
                status_value="failed",
                error_message=str(exc),
                execution_id=exec_id,
            )
            raise

    def run_batch_docking_workflow(
        self,
        user_id: str,
        project_id: str,
        job_ids: list[str],
    ) -> None:
        exec_id = log_agent_execution(
            self.admin,
            project_id=project_id,
            agent_name="Master Orchestrator Agent",
            task=f"Coordinate batch molecular docking ({len(job_ids)} ligands)",
            status_value="running",
            input_metadata={"job_ids": job_ids},
        )
        completed = 0
        failed = 0
        for jid in job_ids:
            self.run_docking_and_interaction_pipeline(user_id, jid)
            row = self.admin.table("docking_jobs").select("execution_status").eq("id", jid).single().execute().data
            if row["execution_status"] == "completed":
                completed += 1
            else:
                failed += 1
        log_agent_execution(
            self.admin,
            project_id=project_id,
            agent_name="Master Orchestrator Agent",
            task=f"Coordinate batch molecular docking ({len(job_ids)} ligands)",
            status_value="completed" if failed == 0 else "completed_with_errors",
            output_metadata={"completed": completed, "failed": failed},
            execution_id=exec_id,
        )

    def run_redocking_validation(
        self,
        user_id: str,
        project_id: str,
        protein_id: str,
        binding_site_id: str,
        resname: str,
        exhaustiveness: int = 8,
        num_modes: int = 9,
        random_seed: int = 42,
    ) -> dict[str, Any]:
        exec_id = log_agent_execution(
            self.admin,
            project_id=project_id,
            agent_name="Validation and Reporting Agent",
            task=f"Co-crystallised ligand redocking validation ({resname})",
            status_value="running",
            input_metadata={"protein_id": protein_id, "resname": resname},
        )
        try:
            prot = self.admin.table("protein_records").select("*").eq("id", protein_id).eq("user_id", user_id).single().execute().data
            site = self.admin.table("binding_sites").select("*").eq("id", binding_site_id).single().execute().data
            if site["confirmation_status"] != "confirmed":
                raise ValueError("Confirm binding site before running redocking validation")
            if not prot.get("prepared_receptor_path"):
                raise ValueError("Prepared receptor PDBQT is missing")

            orig_bytes = download_private_bytes(self.admin, prot["storage_path"], user_id)
            crystal_pdb = extract_cocrystallized_ligand_pdb(
                orig_bytes,
                prot["structure_format"],
                resname=resname,
                chain_id=prot.get("selected_chain"),
            ) or extract_cocrystallized_ligand_pdb(
                orig_bytes,
                prot["structure_format"],
                resname=resname,
                chain_id=None,
            )
            if not crystal_pdb:
                raise ValueError(f"Co-crystallised ligand '{resname}' not found in uploaded structure")

            prepared = prepare_cocrystallized_ligand_for_redocking(crystal_pdb, resname)
            receptor_pdbqt = download_private_bytes(self.admin, prot["prepared_receptor_path"], user_id).decode("utf-8")
            vina_out = run_autodock_vina(
                vina_bin_path=self.settings.vina_bin_path,
                receptor_pdbqt=receptor_pdbqt,
                ligand_pdbqt=prepared.pdbqt_text,
                center_x=float(site["center_x"]),
                center_y=float(site["center_y"]),
                center_z=float(site["center_z"]),
                size_x=float(site["size_x"]),
                size_y=float(site["size_y"]),
                size_z=float(site["size_z"]),
                exhaustiveness=exhaustiveness,
                num_modes=num_modes,
                seed=random_seed,
            )
            best_pose = vina_out.poses[0]
            rmsd_info = compute_pose_rmsd(crystal_pdb, best_pose.pose_pdb or "")

            rec_pdb = (
                download_private_bytes(self.admin, prot["processed_storage_path"], user_id).decode("utf-8")
                if prot.get("processed_storage_path")
                else orig_bytes.decode("utf-8", errors="replace")
            )
            native_inter = analyze_pose_interactions(rec_pdb, "pdb", prepared.pdbqt_text, prot.get("selected_chain"))
            redock_inter = analyze_pose_interactions(rec_pdb, "pdb", best_pose.pose_pdbqt, prot.get("selected_chain"))
            pattern_cmp = compare_interaction_patterns(native_inter, redock_inter)

            summary = {
                "resname": resname,
                "best_docking_score": best_pose.docking_score,
                "rmsd": rmsd_info,
                "interaction_comparison": pattern_cmp,
                "software_version": vina_out.software_version,
                "random_seed": random_seed,
            }
            log_agent_execution(
                self.admin,
                project_id=project_id,
                agent_name="Validation and Reporting Agent",
                task=f"Co-crystallised ligand redocking validation ({resname})",
                status_value="completed",
                output_metadata=summary,
                execution_id=exec_id,
            )
            return summary
        except Exception as exc:
            log_agent_execution(
                self.admin,
                project_id=project_id,
                agent_name="Validation and Reporting Agent",
                task=f"Co-crystallised ligand redocking validation ({resname})",
                status_value="failed",
                error_message=str(exc),
                execution_id=exec_id,
            )
            raise
