-- MaKi · Tablas de la app en Supabase (empieza de cero).
-- Cómo usarlo: en supabase.com, abre el proyecto → SQL Editor → New query → pega todo esto → Run.
-- Son las mismas tablas que tenía la base SQLite (versión 6). Además, cada fila guarda qué terapeuta la creó
-- ("terapeuta") y las reglas de seguridad (RLS) hacen que cada terapeuta solo vea y cambie lo suyo.

create table patients (
  id bigint generated always as identity primary key,
  terapeuta uuid not null default auth.uid() references auth.users (id) on delete cascade,
  name text not null,
  surname text not null,
  age integer not null,
  registration_date text not null,
  dni text,
  fecha_acv text,
  mano_acv text,
  fecha_fin_tratamiento text          -- null = en tratamiento; con fecha = finalizado
);

create table therapy_sessions (
  id bigint generated always as identity primary key,
  terapeuta uuid not null default auth.uid() references auth.users (id) on delete cascade,
  patient_id bigint not null references patients (id) on delete cascade,
  session_date text not null,
  camera_source text,
  planned_exercises text
);

create table sessions (
  id bigint generated always as identity primary key,
  terapeuta uuid not null default auth.uid() references auth.users (id) on delete cascade,
  patient_id bigint not null references patients (id) on delete cascade,
  session_date text not null,
  max_strength_n double precision,
  baseline_strength_n double precision,
  max_strength_percent double precision,
  pinch_independence_percent double precision,
  wrist_rom_degrees double precision,
  exercise text,
  total_repetitions integer,
  valid_repetitions integer,
  result_json text,
  session_type text not null default 'demo',
  therapy_session_id bigint references therapy_sessions (id) on delete cascade
);

create table finger_measurements (
  id bigint generated always as identity primary key,
  terapeuta uuid not null default auth.uid() references auth.users (id) on delete cascade,
  session_id bigint not null references sessions (id) on delete cascade,
  finger text not null,
  rom_degrees double precision not null
);

create table emg_calibrations (
  id bigint generated always as identity primary key,
  terapeuta uuid not null default auth.uid() references auth.users (id) on delete cascade,
  therapy_session_id bigint not null references therapy_sessions (id) on delete cascade,
  patient_id bigint not null references patients (id) on delete cascade,
  calibration_date text not null,
  channel text not null,
  rest_mv double precision,
  threshold_mv double precision,
  mvc_mv double precision,
  mvc_times_rest double precision,
  quality text
);

create index on therapy_sessions (patient_id);
create index on sessions (patient_id);
create index on sessions (therapy_session_id);
create index on finger_measurements (session_id);
create index on emg_calibrations (patient_id);

-- Seguridad: cada terapeuta solo ve y cambia sus propias filas
alter table patients enable row level security;
alter table therapy_sessions enable row level security;
alter table sessions enable row level security;
alter table finger_measurements enable row level security;
alter table emg_calibrations enable row level security;

create policy "solo el terapeuta" on patients
  for all to authenticated
  using (terapeuta = (select auth.uid())) with check (terapeuta = (select auth.uid()));

create policy "solo el terapeuta" on therapy_sessions
  for all to authenticated
  using (terapeuta = (select auth.uid())) with check (terapeuta = (select auth.uid()));

create policy "solo el terapeuta" on sessions
  for all to authenticated
  using (terapeuta = (select auth.uid())) with check (terapeuta = (select auth.uid()));

create policy "solo el terapeuta" on finger_measurements
  for all to authenticated
  using (terapeuta = (select auth.uid())) with check (terapeuta = (select auth.uid()));

create policy "solo el terapeuta" on emg_calibrations
  for all to authenticated
  using (terapeuta = (select auth.uid())) with check (terapeuta = (select auth.uid()));

-- Permisos para los terapeutas conectados (las reglas de arriba siguen limitando a sus propias filas)
grant select, insert, update, delete
  on patients, therapy_sessions, sessions, finger_measurements, emg_calibrations
  to authenticated;
grant usage, select on all sequences in schema public to authenticated;
