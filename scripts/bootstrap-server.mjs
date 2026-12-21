import { spawnSync } from "node:child_process";
import { existsSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

export const SKIP_BOOTSTRAP_ENV = "PI_INVISIBLE_PLAYWRIGHT_BROWSER_SKIP_BOOTSTRAP";
export const PYTHON_ENV = "PI_INVISIBLE_PLAYWRIGHT_BROWSER_PYTHON";
const MINIMUM_PYTHON_MAJOR = 3;
const MINIMUM_PYTHON_MINOR = 14;
const VERSION_PROBE = "import sys; print(f'{sys.version_info[0]}.{sys.version_info[1]}')";

export class ServerBootstrapError extends Error {
  constructor(message, options = {}) {
    super(message, options);
    this.name = "ServerBootstrapError";
  }
}

function runProcess(command, args, options = {}) {
  return spawnSync(command, args, {
    encoding: "utf8",
    env: options.env ?? process.env,
    stdio: options.stdio ?? "inherit",
  });
}

function defaultPackageRoot() {
  return resolve(dirname(fileURLToPath(import.meta.url)), "..");
}

function pythonCandidates(environment) {
  const override = environment[PYTHON_ENV]?.trim();
  if (override !== undefined && override !== "") {
    return [{ command: override, args: [] }];
  }
  return [
    { command: "python3.14", args: [] },
    { command: "python3", args: [] },
    { command: "python", args: [] },
  ];
}

function parsePythonVersion(output) {
  const lines = output.trim().split(/\r?\n/);
  const lastLine = lines[lines.length - 1] ?? "";
  const match = /^(\d+)\.(\d+)$/.exec(lastLine);
  if (match === null) {
    return undefined;
  }
  return { major: Number(match[1]), minor: Number(match[2]) };
}

function isSupportedPython(version) {
  return (
    version.major > MINIMUM_PYTHON_MAJOR ||
    (version.major === MINIMUM_PYTHON_MAJOR && version.minor >= MINIMUM_PYTHON_MINOR)
  );
}

export function findPythonInterpreter({
  environment = process.env,
  runCommand = runProcess,
} = {}) {
  const override = environment[PYTHON_ENV]?.trim();
  for (const candidate of pythonCandidates(environment)) {
    const result = runCommand(candidate.command, [...candidate.args, "-c", VERSION_PROBE], {
      env: environment,
      stdio: "pipe",
    });
    if (result.error !== undefined && result.error !== null) {
      continue;
    }
    if (result.status !== 0) {
      continue;
    }
    const version = parsePythonVersion(String(result.stdout ?? ""));
    if (version === undefined || !isSupportedPython(version)) {
      continue;
    }
    return {
      command: candidate.command,
      args: candidate.args,
      version: `${version.major}.${version.minor}`,
    };
  }
  if (override !== undefined && override !== "") {
    throw new ServerBootstrapError(
      `${PYTHON_ENV} points to ${override}, which is not Python ${MINIMUM_PYTHON_MAJOR}.${MINIMUM_PYTHON_MINOR} or newer`,
    );
  }
  throw new ServerBootstrapError(
    `Python ${MINIMUM_PYTHON_MAJOR}.${MINIMUM_PYTHON_MINOR} or newer is required; install it or set ${PYTHON_ENV} to a Python interpreter`,
  );
}

function runChecked(runCommand, command, args, description, options) {
  const result = runCommand(command, args, options);
  if (result.error !== undefined && result.error !== null) {
    throw new ServerBootstrapError(`${description} failed: ${result.error.message}`, {
      cause: result.error,
    });
  }
  if (result.status !== 0) {
    const stderr = typeof result.stderr === "string" ? result.stderr.trim() : "";
    const detail = stderr === "" ? `exit code ${String(result.status)}` : stderr;
    throw new ServerBootstrapError(`${description} failed: ${detail}`);
  }
}

export function bootstrapServer({
  packageRoot = defaultPackageRoot(),
  environment = process.env,
  runCommand = runProcess,
  pathExists = existsSync,
  log = (message) => process.stdout.write(`${message}\n`),
} = {}) {
  if (environment[SKIP_BOOTSTRAP_ENV] === "1") {
    log(`skipping server bootstrap because ${SKIP_BOOTSTRAP_ENV}=1`);
    return;
  }
  const serverDirectoryPath = join(packageRoot, "server");
  const venvDirectoryPath = join(serverDirectoryPath, ".venv");
  const venvPythonPath = join(venvDirectoryPath, "bin", "python");
  if (!pathExists(venvPythonPath)) {
    const interpreter = findPythonInterpreter({ environment, runCommand });
    log(`creating Python virtual environment with Python ${interpreter.version}`);
    runChecked(
      runCommand,
      interpreter.command,
      [...interpreter.args, "-m", "venv", venvDirectoryPath],
      "creating the server virtual environment",
      { env: environment, stdio: "inherit" },
    );
  }
  log("installing server dependencies");
  runChecked(
    runCommand,
    venvPythonPath,
    [
      "-m",
      "pip",
      "install",
      "--disable-pip-version-check",
      "--no-input",
      "-e",
      serverDirectoryPath,
    ],
    "installing server dependencies",
    { env: environment, stdio: "inherit" },
  );
  log("fetching the invisible-playwright engine");
  runChecked(
    runCommand,
    venvPythonPath,
    ["-m", "invisible_playwright", "fetch"],
    "fetching the invisible-playwright engine",
    { env: environment, stdio: "inherit" },
  );
}

function main() {
  try {
    bootstrapServer();
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    process.stderr.write(`pi-invisible-playwright-browser: ${message}\n`);
    process.exitCode = 1;
  }
}

const entryPoint = process.argv[1] === undefined ? undefined : resolve(process.argv[1]);
if (entryPoint !== undefined && entryPoint === fileURLToPath(import.meta.url)) {
  main();
}
