-- PreDock AI: Idempotent Supabase PostgreSQL Schema, RLS, Storage Buckets, and Realtime Setup
-- Note: Inspect your existing Supabase schema before applying. Uses IF NOT EXISTS and DO blocks
-- so existing compatible tables and buckets are preserved without overwriting data.

create extension if not exists pgcrypto;

-- 1. Users profile table linked to auth.users
create table if not exists public.users (
  id uuid primary key references auth.users(id) on delete cascade,
  email text not null,
  created_at timestamptz not null default now()
);

alter table public.users enable row level security;

do $$
begin
  if not exists (
    select 1 from pg_policies where schemaname = 'public' and tablename = 'users' and policyname = 'users_select_own'
  ) then
    create policy users_select_own on public.users
      for select to authenticated
      using ((select auth.uid()) = id);
  end if;
  if not exists (
    select 1 from pg_policies where schemaname = 'public' and tablename = 'users' and policyname = 'users_insert_own'
  ) then
    create policy users_insert_own on public.users
      for insert to authenticated
      with check ((select auth.uid()) = id);
  end if;
  if not exists (
    select 1 from pg_policies where schemaname = 'public' and tablename = 'users' and policyname = 'users_update_own'
  ) then
    create policy users_update_own on public.users
      for update to authenticated
      using ((select auth.uid()) = id)
      with check ((select auth.uid()) = id);
  end if;
end $$;

-- Sync newly registered auth.users rows into public.users automatically
create or replace function public.handle_new_user()
returns trigger
language plpgsql
security invoker
set search_path = ''
as $$
begin
  insert into public.users (id, email)
  values (new.id, coalesce(new.email, ''))
  on conflict (id) do update set email = excluded.email;
  return new;
end;
$$;

-- 2. Research projects
create table if not exists public.research_projects (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.users(id) on delete cascade,
  project_name text not null,
  description text,
  target_disease text,
  status text not null default 'created',
  created_at timestamptz not null default now()
);

create index if not exists research_projects_user_id_idx on public.research_projects (user_id);
alter table public.research_projects enable row level security;

do $$
begin
  if not exists (
    select 1 from pg_policies where schemaname = 'public' and tablename = 'research_projects' and policyname = 'research_projects_owner_all'
  ) then
    create policy research_projects_owner_all on public.research_projects
      for all to authenticated
      using ((select auth.uid()) = user_id)
      with check ((select auth.uid()) = user_id);
  end if;
end $$;

-- 3. Protein records
create table if not exists public.protein_records (
  id uuid primary key default gen_random_uuid(),
  project_id uuid not null references public.research_projects(id) on delete cascade,
  user_id uuid not null references public.users(id) on delete cascade,
  protein_name text not null,
  accession_id text,
  original_filename text not null,
  storage_path text not null,
  processed_storage_path text,
  prepared_receptor_path text,
  structure_format text not null check (structure_format in ('pdb', 'cif', 'mmcif', 'pdbqt')),
  sequence text,
  selected_chain text,
  validation_status text not null default 'pending',
  structure_version integer not null default 1,
  created_at timestamptz not null default now()
);

create index if not exists protein_records_project_id_idx on public.protein_records (project_id);
create index if not exists protein_records_user_id_idx on public.protein_records (user_id);
alter table public.protein_records enable row level security;

do $$
begin
  if not exists (
    select 1 from pg_policies where schemaname = 'public' and tablename = 'protein_records' and policyname = 'protein_records_owner_all'
  ) then
    create policy protein_records_owner_all on public.protein_records
      for all to authenticated
      using ((select auth.uid()) = user_id)
      with check ((select auth.uid()) = user_id);
  end if;
end $$;

-- 4. Protein analyses
create table if not exists public.protein_analyses (
  id uuid primary key default gen_random_uuid(),
  protein_id uuid not null references public.protein_records(id) on delete cascade,
  quality_report jsonb not null default '{}'::jsonb,
  missing_residues jsonb not null default '[]'::jsonb,
  missing_atoms jsonb not null default '[]'::jsonb,
  structural_observations jsonb not null default '{}'::jsonb,
  analysis_status text not null default 'pending',
  software_version text,
  created_at timestamptz not null default now()
);

create index if not exists protein_analyses_protein_id_idx on public.protein_analyses (protein_id);
alter table public.protein_analyses enable row level security;

do $$
begin
  if not exists (
    select 1 from pg_policies where schemaname = 'public' and tablename = 'protein_analyses' and policyname = 'protein_analyses_owner_all'
  ) then
    create policy protein_analyses_owner_all on public.protein_analyses
      for all to authenticated
      using (
        exists (
          select 1 from public.protein_records pr
          where pr.id = protein_id and pr.user_id = (select auth.uid())
        )
      )
      with check (
        exists (
          select 1 from public.protein_records pr
          where pr.id = protein_id and pr.user_id = (select auth.uid())
        )
      );
  end if;
end $$;

-- 5. Binding sites
create table if not exists public.binding_sites (
  id uuid primary key default gen_random_uuid(),
  protein_id uuid not null references public.protein_records(id) on delete cascade,
  chain_id text,
  center_x double precision not null,
  center_y double precision not null,
  center_z double precision not null,
  size_x double precision not null check (size_x > 0),
  size_y double precision not null check (size_y > 0),
  size_z double precision not null check (size_z > 0),
  residues jsonb not null default '[]'::jsonb,
  identification_method text not null,
  confidence_score double precision,
  limitations text,
  confirmation_status text not null default 'pending_confirmation'
    check (confirmation_status in ('pending_confirmation', 'confirmed', 'rejected')),
  created_at timestamptz not null default now()
);

create index if not exists binding_sites_protein_id_idx on public.binding_sites (protein_id);
alter table public.binding_sites enable row level security;

do $$
begin
  if not exists (
    select 1 from pg_policies where schemaname = 'public' and tablename = 'binding_sites' and policyname = 'binding_sites_owner_all'
  ) then
    create policy binding_sites_owner_all on public.binding_sites
      for all to authenticated
      using (
        exists (
          select 1 from public.protein_records pr
          where pr.id = protein_id and pr.user_id = (select auth.uid())
        )
      )
      with check (
        exists (
          select 1 from public.protein_records pr
          where pr.id = protein_id and pr.user_id = (select auth.uid())
        )
      );
  end if;
end $$;

-- 6. Ligand records
create table if not exists public.ligand_records (
  id uuid primary key default gen_random_uuid(),
  project_id uuid not null references public.research_projects(id) on delete cascade,
  ligand_name text not null,
  pubchem_id text,
  chembl_id text,
  smiles text,
  molecular_formula text,
  molecular_weight double precision,
  descriptors jsonb not null default '{}'::jsonb,
  storage_path text,
  prepared_storage_path text,
  validation_status text not null default 'pending',
  created_at timestamptz not null default now()
);

create index if not exists ligand_records_project_id_idx on public.ligand_records (project_id);
alter table public.ligand_records enable row level security;

do $$
begin
  if not exists (
    select 1 from pg_policies where schemaname = 'public' and tablename = 'ligand_records' and policyname = 'ligand_records_owner_all'
  ) then
    create policy ligand_records_owner_all on public.ligand_records
      for all to authenticated
      using (
        exists (
          select 1 from public.research_projects rp
          where rp.id = project_id and rp.user_id = (select auth.uid())
        )
      )
      with check (
        exists (
          select 1 from public.research_projects rp
          where rp.id = project_id and rp.user_id = (select auth.uid())
        )
      );
  end if;
end $$;

-- 7. Docking jobs
create table if not exists public.docking_jobs (
  id uuid primary key default gen_random_uuid(),
  project_id uuid not null references public.research_projects(id) on delete cascade,
  protein_id uuid not null references public.protein_records(id) on delete cascade,
  ligand_id uuid not null references public.ligand_records(id) on delete cascade,
  binding_site_id uuid not null references public.binding_sites(id) on delete cascade,
  protein_structure_version integer not null default 1,
  docking_parameters jsonb not null default '{}'::jsonb,
  execution_status text not null default 'queued',
  software_version text,
  random_seed integer,
  execution_logs text,
  started_at timestamptz,
  completed_at timestamptz,
  created_at timestamptz not null default now()
);

create index if not exists docking_jobs_project_id_idx on public.docking_jobs (project_id);
create index if not exists docking_jobs_protein_id_idx on public.docking_jobs (protein_id);
create index if not exists docking_jobs_ligand_id_idx on public.docking_jobs (ligand_id);
create index if not exists docking_jobs_binding_site_id_idx on public.docking_jobs (binding_site_id);
alter table public.docking_jobs enable row level security;

do $$
begin
  if not exists (
    select 1 from pg_policies where schemaname = 'public' and tablename = 'docking_jobs' and policyname = 'docking_jobs_owner_all'
  ) then
    create policy docking_jobs_owner_all on public.docking_jobs
      for all to authenticated
      using (
        exists (
          select 1 from public.research_projects rp
          where rp.id = project_id and rp.user_id = (select auth.uid())
        )
      )
      with check (
        exists (
          select 1 from public.research_projects rp
          where rp.id = project_id and rp.user_id = (select auth.uid())
        )
      );
  end if;
end $$;

-- 8. Docking results
create table if not exists public.docking_results (
  id uuid primary key default gen_random_uuid(),
  docking_job_id uuid not null references public.docking_jobs(id) on delete cascade,
  docking_score double precision not null,
  pose_number integer not null,
  pose_storage_path text not null,
  rmsd_information jsonb not null default '{}'::jsonb,
  execution_metadata jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);

create index if not exists docking_results_job_id_idx on public.docking_results (docking_job_id);
alter table public.docking_results enable row level security;

do $$
begin
  if not exists (
    select 1 from pg_policies where schemaname = 'public' and tablename = 'docking_results' and policyname = 'docking_results_owner_all'
  ) then
    create policy docking_results_owner_all on public.docking_results
      for all to authenticated
      using (
        exists (
          select 1 from public.docking_jobs dj
          join public.research_projects rp on rp.id = dj.project_id
          where dj.id = docking_job_id and rp.user_id = (select auth.uid())
        )
      )
      with check (
        exists (
          select 1 from public.docking_jobs dj
          join public.research_projects rp on rp.id = dj.project_id
          where dj.id = docking_job_id and rp.user_id = (select auth.uid())
        )
      );
  end if;
end $$;

-- 9. Interaction results
create table if not exists public.interaction_results (
  id uuid primary key default gen_random_uuid(),
  docking_result_id uuid not null references public.docking_results(id) on delete cascade,
  interacting_residues jsonb not null default '[]'::jsonb,
  hydrogen_bonds jsonb not null default '[]'::jsonb,
  hydrophobic_interactions jsonb not null default '[]'::jsonb,
  salt_bridges jsonb not null default '[]'::jsonb,
  aromatic_interactions jsonb not null default '[]'::jsonb,
  interaction_summary jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);

create index if not exists interaction_results_result_id_idx on public.interaction_results (docking_result_id);
alter table public.interaction_results enable row level security;

do $$
begin
  if not exists (
    select 1 from pg_policies where schemaname = 'public' and tablename = 'interaction_results' and policyname = 'interaction_results_owner_all'
  ) then
    create policy interaction_results_owner_all on public.interaction_results
      for all to authenticated
      using (
        exists (
          select 1 from public.docking_results dr
          join public.docking_jobs dj on dj.id = dr.docking_job_id
          join public.research_projects rp on rp.id = dj.project_id
          where dr.id = docking_result_id and rp.user_id = (select auth.uid())
        )
      )
      with check (
        exists (
          select 1 from public.docking_results dr
          join public.docking_jobs dj on dj.id = dr.docking_job_id
          join public.research_projects rp on rp.id = dj.project_id
          where dr.id = docking_result_id and rp.user_id = (select auth.uid())
        )
      );
  end if;
end $$;

-- 10. Agent executions
create table if not exists public.agent_executions (
  id uuid primary key default gen_random_uuid(),
  project_id uuid not null references public.research_projects(id) on delete cascade,
  agent_name text not null,
  task text not null,
  input_metadata jsonb not null default '{}'::jsonb,
  output_metadata jsonb not null default '{}'::jsonb,
  execution_status text not null default 'queued',
  error_message text,
  started_at timestamptz,
  completed_at timestamptz,
  created_at timestamptz not null default now()
);

create index if not exists agent_executions_project_id_idx on public.agent_executions (project_id);
alter table public.agent_executions enable row level security;

do $$
begin
  if not exists (
    select 1 from pg_policies where schemaname = 'public' and tablename = 'agent_executions' and policyname = 'agent_executions_owner_all'
  ) then
    create policy agent_executions_owner_all on public.agent_executions
      for all to authenticated
      using (
        exists (
          select 1 from public.research_projects rp
          where rp.id = project_id and rp.user_id = (select auth.uid())
        )
      )
      with check (
        exists (
          select 1 from public.research_projects rp
          where rp.id = project_id and rp.user_id = (select auth.uid())
        )
      );
  end if;
end $$;

-- 11. PyMOL visualisations
create table if not exists public.pymol_visualisations (
  id uuid primary key default gen_random_uuid(),
  project_id uuid not null references public.research_projects(id) on delete cascade,
  protein_id uuid not null references public.protein_records(id) on delete cascade,
  docking_result_id uuid references public.docking_results(id) on delete set null,
  image_storage_path text,
  session_storage_path text,
  visualisation_metadata jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);

create index if not exists pymol_visualisations_project_id_idx on public.pymol_visualisations (project_id);
create index if not exists pymol_visualisations_protein_id_idx on public.pymol_visualisations (protein_id);
create index if not exists pymol_visualisations_result_id_idx on public.pymol_visualisations (docking_result_id);
alter table public.pymol_visualisations enable row level security;

do $$
begin
  if not exists (
    select 1 from pg_policies where schemaname = 'public' and tablename = 'pymol_visualisations' and policyname = 'pymol_visualisations_owner_all'
  ) then
    create policy pymol_visualisations_owner_all on public.pymol_visualisations
      for all to authenticated
      using (
        exists (
          select 1 from public.research_projects rp
          where rp.id = project_id and rp.user_id = (select auth.uid())
        )
      )
      with check (
        exists (
          select 1 from public.research_projects rp
          where rp.id = project_id and rp.user_id = (select auth.uid())
        )
      );
  end if;
end $$;

-- 12. Literature references
create table if not exists public.literature_references (
  id uuid primary key default gen_random_uuid(),
  project_id uuid not null references public.research_projects(id) on delete cascade,
  title text not null,
  authors jsonb not null default '[]'::jsonb,
  doi text,
  source_url text,
  abstract text,
  publication_year integer,
  created_at timestamptz not null default now()
);

create index if not exists literature_references_project_id_idx on public.literature_references (project_id);
alter table public.literature_references enable row level security;

do $$
begin
  if not exists (
    select 1 from pg_policies where schemaname = 'public' and tablename = 'literature_references' and policyname = 'literature_references_owner_all'
  ) then
    create policy literature_references_owner_all on public.literature_references
      for all to authenticated
      using (
        exists (
          select 1 from public.research_projects rp
          where rp.id = project_id and rp.user_id = (select auth.uid())
        )
      )
      with check (
        exists (
          select 1 from public.research_projects rp
          where rp.id = project_id and rp.user_id = (select auth.uid())
        )
      );
  end if;
end $$;

-- 13. Research reports
create table if not exists public.research_reports (
  id uuid primary key default gen_random_uuid(),
  project_id uuid not null references public.research_projects(id) on delete cascade,
  report_title text not null,
  storage_path text not null,
  report_metadata jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);

create index if not exists research_reports_project_id_idx on public.research_reports (project_id);
alter table public.research_reports enable row level security;

do $$
begin
  if not exists (
    select 1 from pg_policies where schemaname = 'public' and tablename = 'research_reports' and policyname = 'research_reports_owner_all'
  ) then
    create policy research_reports_owner_all on public.research_reports
      for all to authenticated
      using (
        exists (
          select 1 from public.research_projects rp
          where rp.id = project_id and rp.user_id = (select auth.uid())
        )
      )
      with check (
        exists (
          select 1 from public.research_projects rp
          where rp.id = project_id and rp.user_id = (select auth.uid())
        )
      );
  end if;
end $$;

-- 14. Private Storage Buckets (create only if missing)
insert into storage.buckets (id, name, public)
values
  ('protein-originals', 'protein-originals', false),
  ('protein-processed', 'protein-processed', false),
  ('ligand-originals', 'ligand-originals', false),
  ('ligand-prepared', 'ligand-prepared', false),
  ('docking-results', 'docking-results', false),
  ('visualisations', 'visualisations', false),
  ('research-reports', 'research-reports', false)
on conflict (id) do nothing;

-- Storage RLS: user folder prefix {user_id}/...
do $$
begin
  if not exists (
    select 1 from pg_policies where schemaname = 'storage' and tablename = 'objects' and policyname = 'predock_storage_user_select'
  ) then
    create policy predock_storage_user_select on storage.objects
      for select to authenticated
      using (
        bucket_id in (
          'protein-originals', 'protein-processed',
          'ligand-originals', 'ligand-prepared',
          'docking-results', 'visualisations', 'research-reports'
        )
        and (storage.foldername(name))[1] = (select auth.uid())::text
      );
  end if;
  if not exists (
    select 1 from pg_policies where schemaname = 'storage' and tablename = 'objects' and policyname = 'predock_storage_user_insert'
  ) then
    create policy predock_storage_user_insert on storage.objects
      for insert to authenticated
      with check (
        bucket_id in (
          'protein-originals', 'protein-processed',
          'ligand-originals', 'ligand-prepared',
          'docking-results', 'visualisations', 'research-reports'
        )
        and (storage.foldername(name))[1] = (select auth.uid())::text
      );
  end if;
  if not exists (
    select 1 from pg_policies where schemaname = 'storage' and tablename = 'objects' and policyname = 'predock_storage_user_delete'
  ) then
    create policy predock_storage_user_delete on storage.objects
      for delete to authenticated
      using (
        bucket_id in (
          'protein-originals', 'protein-processed',
          'ligand-originals', 'ligand-prepared',
          'docking-results', 'visualisations', 'research-reports'
        )
        and (storage.foldername(name))[1] = (select auth.uid())::text
      );
  end if;
end $$;

-- 15. Realtime publication for live job & agent updates
do $$
declare
  tbl text;
begin
  if exists (select 1 from pg_publication where pubname = 'supabase_realtime') then
    foreach tbl in array array['research_projects', 'protein_analyses', 'docking_jobs', 'agent_executions']
    loop
      if not exists (
        select 1 from pg_publication_tables
        where pubname = 'supabase_realtime' and schemaname = 'public' and tablename = tbl
      ) then
        execute format('alter publication supabase_realtime add table public.%I', tbl);
      end if;
    end loop;
  end if;
end $$;
