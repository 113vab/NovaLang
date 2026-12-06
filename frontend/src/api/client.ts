import type {
  CompileRequest,
  CompileResponse,
  HealthResponse,
  SampleCategory,
  SampleDifficulty,
  SampleListResponseDTO,
  SampleProgramDTO,
  TestRunRequestDTO,
  TestRunResponseDTO,
  TestSuitesResponseDTO,
} from "../types/compiler";

const API_BASE = "/api";

async function parseErrorMessage(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as {
      detail?: string | { message?: string };
    };
    if (typeof body.detail === "string") {
      return body.detail;
    }
    if (body.detail && typeof body.detail.message === "string") {
      return body.detail.message;
    }
  } catch {
    // Ignore non-JSON error body
  }
  return `Request failed with HTTP ${response.status}`;
}

export async function fetchHealth(): Promise<HealthResponse> {
  const response = await fetch(`${API_BASE}/health`);
  if (!response.ok) {
    throw new Error(await parseErrorMessage(response));
  }
  return response.json() as Promise<HealthResponse>;
}

export async function fetchSamples(filters?: {
  category?: SampleCategory;
  difficulty?: SampleDifficulty;
  valid?: boolean;
}): Promise<SampleListResponseDTO> {
  const params = new URLSearchParams();
  if (filters?.category) params.set("category", filters.category);
  if (filters?.difficulty) params.set("difficulty", filters.difficulty);
  if (filters?.valid !== undefined) params.set("valid", String(filters.valid));
  const qs = params.toString();
  const response = await fetch(`${API_BASE}/samples${qs ? `?${qs}` : ""}`);
  if (!response.ok) {
    throw new Error(await parseErrorMessage(response));
  }
  return response.json() as Promise<SampleListResponseDTO>;
}

export async function fetchSampleById(sampleId: string): Promise<SampleProgramDTO> {
  const response = await fetch(`${API_BASE}/samples/${encodeURIComponent(sampleId)}`);
  if (!response.ok) {
    throw new Error(await parseErrorMessage(response));
  }
  return response.json() as Promise<SampleProgramDTO>;
}

export async function compileSource(payload: CompileRequest): Promise<CompileResponse> {
  const response = await fetch(`${API_BASE}/compile`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(await parseErrorMessage(response));
  }
  return response.json() as Promise<CompileResponse>;
}

export async function fetchTestLabSuites(
  signal?: AbortSignal
): Promise<TestSuitesResponseDTO> {
  const response = await fetch(`${API_BASE}/test-lab/suites`, { signal });
  if (!response.ok) {
    throw new Error(await parseErrorMessage(response));
  }
  return response.json() as Promise<TestSuitesResponseDTO>;
}

export async function runTestLab(
  payload: TestRunRequestDTO = {},
  signal?: AbortSignal
): Promise<TestRunResponseDTO> {
  const response = await fetch(`${API_BASE}/test-lab/run`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    signal,
  });
  if (!response.ok) {
    throw new Error(await parseErrorMessage(response));
  }
  return response.json() as Promise<TestRunResponseDTO>;
}
