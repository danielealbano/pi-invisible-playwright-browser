import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

export interface RepoLayout {
  repoRoot: string;
  serverPythonPath: string;
}

export function resolveRepoLayout(entryModuleUrl: string): RepoLayout {
  const repoRoot = dirname(fileURLToPath(entryModuleUrl));
  return {
    repoRoot,
    serverPythonPath: join(repoRoot, "server", ".venv", "bin", "python"),
  };
}
