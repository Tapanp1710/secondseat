// `npm run env:check` (apps/sunday): runs scripts/env_check.py with the project's virtualenv Python when present.
import { spawnSync } from 'node:child_process';
import { existsSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const candidates = [path.join(root, '.venv', 'Scripts', 'python.exe'), path.join(root, '.venv', 'bin', 'python'), 'python3', 'python'];
const py = candidates.find((c) => !c.includes(path.sep) || existsSync(c));
const args = [path.join(root, 'scripts', 'env_check.py'), ...process.argv.slice(2)];
if (!process.argv.includes('--env-file') && existsSync(path.join(root, '.env'))) args.push('--env-file', path.join(root, '.env'));
const r = spawnSync(py, args, { stdio: 'inherit' });
process.exit(r.status ?? 1);
