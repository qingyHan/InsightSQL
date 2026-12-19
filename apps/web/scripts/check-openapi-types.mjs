import { spawnSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const scriptDirectory = dirname(fileURLToPath(import.meta.url));
const webDirectory = resolve(scriptDirectory, "..");
const contractPath = resolve(
  webDirectory,
  "../../packages/contracts/openapi/openapi.json",
);
const committedTypesPath = resolve(webDirectory, "src/types/api.gen.ts");
const cliPath = resolve(
  webDirectory,
  "node_modules/openapi-typescript/bin/cli.js",
);
const temporaryDirectory = mkdtempSync(join(tmpdir(), "insightsql-openapi-"));
const generatedTypesPath = join(temporaryDirectory, "api.gen.ts");

try {
  const generation = spawnSync(
    process.execPath,
    [cliPath, contractPath, "-o", generatedTypesPath],
    { cwd: webDirectory, stdio: "inherit" },
  );
  if (generation.error) {
    throw generation.error;
  }
  if (generation.status !== 0) {
    process.exitCode = generation.status ?? 1;
  } else {
    const generatedTypes = readFileSync(generatedTypesPath);
    const committedTypes = readFileSync(committedTypesPath);
    if (!generatedTypes.equals(committedTypes)) {
      console.error(
        "Generated OpenAPI types are stale. Run `npm run gen:types` and commit the result.",
      );
      process.exitCode = 1;
    } else {
      console.log("Generated OpenAPI types are synchronized.");
    }
  }
} finally {
  rmSync(temporaryDirectory, { recursive: true, force: true });
}
