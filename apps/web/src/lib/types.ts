// Miroir des schémas de l'API (apps/api). À générer depuis OpenAPI quand l'API se stabilisera.
export type Role = "owner" | "admin" | "engineer" | "analyst" | "viewer";

export type Me = {
  id: string;
  email: string;
  name: string;
  active_organization_id: string | null;
  memberships: {
    organization_id: string;
    organization_name: string;
    role: Role;
  }[];
};

export type Sector =
  "plastics" | "pharma" | "food" | "brewing" | "chemical" | "other";

export type Project = {
  id: string;
  name: string;
  sector: Sector;
  description: string;
  created_at: string;
  updated_at: string;
};

export type Variable = {
  name: string;
  symbol: string;
  unit: string;
  description: string;
  default: number;
  bounds: [number | null, number | null];
  valid_range: [number, number] | null;
  illustrative_default: boolean;
};

export type ModelCard = {
  id: string;
  version: string;
  title: string;
  sector: string;
  level: string;
  summary: string;
  equations: string[];
  assumptions: string[];
  limits: string[];
  references: string[];
  parameters: Variable[];
  states: Variable[];
  default_horizon_s: number;
  default_method: string;
  /** position : modèle stationnaire, résultats = profils le long de x et grandeurs calculées. */
  axis: "time" | "position";
  outputs: Variable[];
};

/** Origine d'une valeur : aucune valeur n'entre dans un calcul sans dire d'où elle vient. */
export type ValueSource = {
  source: "user" | "material_db" | "dataset" | "assumption" | "illustrative";
  reference: string;
};

export type Version = {
  id: string;
  number: number;
  model_id: string;
  model_version: string;
  parameters: Record<string, number>;
  initial_state: Record<string, number>;
  sources: Record<string, ValueSource>;
  spec: Record<string, unknown> | null; // étude avancée : spécification complète
  comment: string;
  created_at: string;
};

export type Study = {
  id: string;
  project_id: string;
  name: string;
  model_id: string;
  created_at: string;
  latest_version: Version;
};

// model : null pour une étude avancée (spécification complète, pas de fiche de bibliothèque).
export type StudyDetail = Study & {
  versions: Version[];
  model: ModelCard | null;
};
export type LibraryStudy = StudyDetail & { model: ModelCard };

export type SolverSettings = {
  horizon_s: number | null;
  method: string | null;
  rtol: number;
  atol: number;
  n_points: number;
};

export type Scenario = {
  id: string;
  study_version_id: string;
  name: string;
  overrides: Record<string, number>;
  initial_state: Record<string, number>;
  settings: SolverSettings;
  created_at: string;
};

export type RunStatus =
  "queued" | "running" | "succeeded" | "failed" | "timeout";

export type RunSummary = {
  id: string;
  scenario_id: string;
  status: RunStatus;
  queued_at: string;
  started_at: string | null;
  finished_at: string | null;
  error: string | null;
};

export type StudyRun = RunSummary & { scenario_name: string };

export type RunDetail = RunSummary & {
  study_id: string;
  study_name: string;
  scenario_name: string;
  model_id: string;
  model_version: string;
  inputs: {
    parameters: Record<string, number>;
    initial_state: Record<string, number>;
    settings: SolverSettings;
  };
  sim_core_version: string | null;
  fingerprint: string | null;
  solver_report: {
    method: string;
    rtol: number;
    atol: number;
    steps: number;
    rhs_evaluations: number;
    jacobian_evaluations: number;
    message: string;
    isolation?: "network_off" | "none"; // absent des runs antérieurs à la tranche 1.6
  } | null;
  warnings: { variable: string; message: string }[];
  confidence: {
    level: "exploratory" | "unverified";
    label: string;
    reasons: string[];
  };
  result: {
    time_s?: number[]; // modèle dynamique
    position_m?: number[]; // modèle stationnaire
    outputs?: Record<string, number | null>;
    series: Record<string, number[]>;
    units: Record<string, string>;
    field_tx?: number[][]; // études avancées 1D : (temps, position)
    field?: import("@/components/FieldView").Field; // éléments finis
  } | null;
  cpu_seconds: number | null;
  model: ModelCard | null;
};

export type LibraryRun = RunDetail & { model: ModelCard };

export const isLibraryStudy = (s: StudyDetail): s is LibraryStudy =>
  s.model !== null;
export const isLibraryRun = (r: RunDetail): r is LibraryRun => r.model !== null;

export type CopilotAction = {
  id: string;
  tool: string;
  input: Record<string, unknown>;
  output: Record<string, unknown> | unknown[] | null;
  status: "done" | "error" | "pending" | "confirmed" | "cancelled";
};

export type ConversationSummary = { id: string; title: string; updated_at: string };

export type Conversation = ConversationSummary & {
  messages: {
    role: "user" | "assistant";
    text: string;
    actions: CopilotAction[];
    unsourced: string[];
  }[];
};
