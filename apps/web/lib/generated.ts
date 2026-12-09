// Generated contract snapshot. Regenerate from FastAPI OpenAPI with npm run contracts.
export interface components {
  schemas: {
    Credentials: {
      email: string;
      password: string;
    };
    Account: {
      id: string;
      email: string;
      created_at: string;
    };
    JobView: {
      id: string;
      upload_id: string;
      filename: string;
      status: string;
      stage: string;
      attempt: number;
      error_code: string | null;
      created_at: string;
      updated_at: string;
    };
    JobPage: {
      items: Array<components["schemas"]["JobView"]>;
      next_cursor: string | null;
    };
    EventView: {
      sequence: number;
      code: string;
      level: string;
      message: string;
      created_at: string;
    };
    JobCreated: {
      id: string;
      upload_id: string;
    };
    Target: {
      minecraft: "1.17.1";
      loader: "forge";
      forge: "37.1.1";
      java: 16;
    };
    InputEvidence: {
      filename: string;
      size: number;
      sha256: string;
    };
    Dependency: {
      owner: string;
      id: string;
      constraint: string | null;
      required: boolean | null;
      side: string | null;
    };
    Mod: {
      id: string;
      version: string | null;
      name: string | null;
    };
    JavaHeaderExample: {
      path: string;
      major: number;
    };
    JavaTargetHeaders: {
      above_target_count: number;
      examples: Array<components["schemas"]["JavaHeaderExample"]>;
    };
    Metadata: {
      loader: "forge" | "fabric" | "neoforge" | "ambiguous" | "unknown";
      loader_markers: Array<string>;
      sources: Array<string>;
      mods: Array<components["schemas"]["Mod"]>;
      manifest: Record<string, string>;
      minecraft_constraints: Array<string>;
      loader_constraints: Array<string>;
      dependencies: Array<components["schemas"]["Dependency"]>;
      licences: Array<string>;
      class_major_by_location: Record<string, Record<number, number>>;
      highest_class_major: number | null;
      malformed_class_headers: number;
      java_evidence: "above_java_16" | "headers_within_java_16" | "unknown";
      skipped: Record<string, number>;
      java_target_headers?: components["schemas"]["JavaTargetHeaders"] | null;
    };
    Download: {
      filename: string;
      url: string;
      size: number;
      primary: boolean;
      sha512: string | null;
    };
    Version: {
      id: string;
      number: string;
      channel: "release" | "beta" | "alpha";
      url: string;
      files: Array<components["schemas"]["Download"]>;
    };
    Lookup: {
      status: "found" | "not_found_on_modrinth" | "identity_unknown" | "unavailable";
      match_method: "user_selected" | "file_hash" | null;
      project_id: string | null;
      title: string | null;
      checked_at: string | null;
      reason: string | null;
      retry_after: number | null;
      versions: Array<components["schemas"]["Version"]>;
    };
    Finding: {
      code: string;
      severity: "info" | "warning" | "error";
      message: string;
      evidence: Array<string>;
    };
    Verification: {
      build: "not_run";
      game_test: "not_run";
    };
    CompatibilityReport: {
      schema_version: 1;
      target: components["schemas"]["Target"];
      input_evidence: components["schemas"]["InputEvidence"];
      official_release_lookup: components["schemas"]["Lookup"];
      metadata: components["schemas"]["Metadata"];
      findings: Array<components["schemas"]["Finding"]>;
      limitations: Array<string>;
      verification: components["schemas"]["Verification"];
    };
  };
}
