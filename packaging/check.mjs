import { execFileSync } from 'node:child_process';
import {
  closeSync, mkdirSync, openSync, readdirSync, readFileSync, renameSync, rmSync, writeFileSync,
} from 'node:fs';
import { fileURLToPath } from 'node:url';

process.chdir(fileURLToPath(new URL('..', import.meta.url)));
process.env.BLOOD_CPU = 'generic';

function output(command, args) {
  return execFileSync(command, args, {
    encoding: 'utf8',
    stdio: ['ignore', 'pipe', 'inherit'],
  }).trim();
}

const blood = output('blood', ['--version']);
if (!/^blood 0\.0\.28\b/.test(blood)) throw new Error(`Expected Blood 0.0.28, found ${blood}`);
const clang = output(process.env.BLOOD_CC || 'clang', ['--version']).split(/\r?\n/)[0];
const binary = process.platform === 'win32' ? 'build/clox-core.exe' : 'build/clox-core';
const flags = ['--opt', '1', '--lto', 'off'];
console.log(blood, clang, 'CPU:', process.env.BLOOD_CPU, ...flags);
mkdirSync('build', { recursive: true });

for (const args of [
  ['check'],
  ['lint'],
  ['test', 'clox_core', 'clox_engine', 'clox_render', 'clox_host', 'clox_net', '--engine', 'native'],
  ['build', 'clox_host.main', ...flags, '-o', binary],
]) {
  execFileSync('blood', ['--frozen', ...args], { stdio: 'inherit' });
}

const tests = readdirSync('tests').filter(name => name.endsWith('.test.mjs')).sort();
if (!tests.length) throw new Error('No extension tests found');
const testFiles = tests.map(name => `tests/${name}`);
execFileSync(process.execPath, ['--test', '--test-isolation=none', ...testFiles], { stdio: 'inherit' });

// A regular file also works when sandboxed Node child processes cannot write to pipes.
const pending = `build/rank-${process.pid}.json`;
const results = openSync(pending, 'wx');
try {
  try {
    execFileSync(process.execPath, ['benchmarks/rank.mjs'], {
      stdio: ['ignore', results, 'inherit'],
    });
  } finally {
    closeSync(results);
  }
  const ranking = JSON.parse(readFileSync(pending, 'utf8'));
  const toolchain = { blood, clang, cpuTarget: process.env.BLOOD_CPU, flags };
  const report = JSON.stringify({ ...ranking, toolchain }, null, 2);
  writeFileSync(pending, report + '\n');
  renameSync(pending, 'build/rank.json');
  console.log(report);
} finally {
  rmSync(pending, { force: true });
}
