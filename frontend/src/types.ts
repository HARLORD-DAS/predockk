export interface ResearchProject {
  id: string
  user_id: string
  project_name: string
  description: string | null
  target_disease: string | null
  status: string
  created_at: string
}

export interface ProteinRecord {
  id: string
  project_id: string
  protein_name: string
  accession_id: string | null
  original_filename: string
  storage_path: string
  processed_storage_path: string | null
  prepared_receptor_path: string | null
  structure_format: string
  sequence: string | null
  selected_chain: string | null
  validation_status: string
  structure_version: number
  created_at: string
}

export interface ProteinAnalysis {
  id: string
  protein_id: string
  quality_report: {
    atom_count?: number
    total_atoms?: number
    chain_count?: number
    chains?: Array<{ chain_id: string; residue_count: number }>
    waters_count?: number
    cofactor_count?: number
    metal_ion_count?: number
    cocrystallized_ligand_count?: number
    experimental_method?: string | null
    resolution_angstrom?: number | null
    warnings?: string[]
    docking_readiness?: string
  }
  missing_residues: Array<{ chain: string; resname: string; resseq: number }>
  missing_atoms: Array<{ chain: string; resname: string; resseq: number; observed_heavy_atoms: number; expected_heavy_atoms: number }>
  structural_observations: Record<string, unknown>
  analysis_status: string
  software_version: string | null
  created_at: string
}

export interface BindingSite {
  id: string
  protein_id: string
  chain_id: string | null
  center_x: number
  center_y: number
  center_z: number
  size_x: number
  size_y: number
  size_z: number
  residues: Array<{ chain: string; resname: string; resseq: number; min_distance_angstrom: number }>
  identification_method: string
  confidence_score: number | null
  limitations: string | null
  confirmation_status: 'pending_confirmation' | 'confirmed' | 'rejected'
  created_at: string
}

export interface LigandRecord {
  id: string
  project_id: string
  ligand_name: string
  pubchem_id: string | null
  chembl_id: string | null
  smiles: string | null
  molecular_formula: string | null
  molecular_weight: number | null
  descriptors: Record<string, unknown>
  storage_path: string | null
  prepared_storage_path: string | null
  validation_status: string
  created_at: string
}

export interface DockingJob {
  id: string
  project_id: string
  protein_id: string
  ligand_id: string
  binding_site_id: string
  protein_structure_version: number
  docking_parameters: Record<string, unknown>
  execution_status: string
  software_version: string | null
  random_seed: number | null
  execution_logs: string | null
  started_at: string | null
  completed_at: string | null
  created_at: string
}

export interface DockingResult {
  id: string
  docking_job_id: string
  docking_score: number
  pose_number: number
  pose_storage_path: string
  rmsd_information: Record<string, unknown>
  execution_metadata: Record<string, unknown>
  created_at: string
}

export interface InteractionResult {
  id: string
  docking_result_id: string
  interacting_residues: Array<{
    residue: string
    chain: string
    resname: string
    resseq: number
    min_distance_angstrom: number
    interaction_types: string[]
  }>
  hydrogen_bonds: Array<{ residue: string; receptor_atom: string; ligand_atom: string; distance_angstrom: number }>
  hydrophobic_interactions: Array<{ residue: string; receptor_atom: string; ligand_atom: string; distance_angstrom: number }>
  salt_bridges: Array<{ residue: string; receptor_atom: string; ligand_atom: string; distance_angstrom: number }>
  aromatic_interactions: Array<{ residue: string; centroid_distance_angstrom: number }>
  interaction_summary: Record<string, unknown>
}

export interface AgentExecution {
  id: string
  project_id: string
  agent_name: string
  task: string
  input_metadata: Record<string, unknown>
  output_metadata: Record<string, unknown>
  execution_status: string
  error_message: string | null
  started_at: string | null
  completed_at: string | null
  created_at: string
}

export interface PyMOLVisualisation {
  id: string
  project_id: string
  protein_id: string
  docking_result_id: string | null
  image_storage_path: string | null
  session_storage_path: string | null
  image_signed_url?: string
  session_signed_url?: string
  visualisation_metadata: Record<string, unknown>
  created_at: string
}

export interface LiteratureReference {
  id: string
  project_id: string
  title: string
  authors: string[]
  doi: string | null
  source_url: string | null
  abstract: string | null
  publication_year: number | null
}

export interface ResearchReport {
  id: string
  project_id: string
  report_title: string
  storage_path: string
  signed_url?: string
  report_metadata: Record<string, unknown>
  created_at: string
}

export interface ProjectOverview {
  project: ResearchProject
  proteins: ProteinRecord[]
  analyses: ProteinAnalysis[]
  binding_sites: BindingSite[]
  ligands: LigandRecord[]
  docking_jobs: DockingJob[]
  docking_results: DockingResult[]
  interactions: InteractionResult[]
  agent_executions: AgentExecution[]
  visualisations: PyMOLVisualisation[]
  literature: LiteratureReference[]
  reports: ResearchReport[]
}
