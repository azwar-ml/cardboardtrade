import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { sourceFingerprint, checkBuild } from './console-build.mjs';

test('build proof tracks source and build identity independently of business data', (context) => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'cardboard-build-proof-'));
  context.after(() => fs.rmSync(root, { recursive: true, force: true }));

  const component = path.join(root, 'components', 'Agent.tsx');
  const buildId = path.join(root, '.next', 'BUILD_ID');
  fs.mkdirSync(path.dirname(component));
  fs.mkdirSync(path.dirname(buildId));
  fs.writeFileSync(component, 'implemented dashboard');
  fs.writeFileSync(buildId, 'test-build');
  assert.equal(checkBuild(root, '.next'), false);

  function recordProof() {
    fs.writeFileSync(path.join(root, '.next', 'console-build.json'), JSON.stringify({
      version: 1, build_id: 'test-build', source_fingerprint: sourceFingerprint(root),
    }));
  }

  recordProof();
  assert.equal(checkBuild(root, '.next'), true);
  fs.writeFileSync(component, 'updated dashboard');
  assert.equal(checkBuild(root, '.next'), false);

  recordProof();
  assert.equal(checkBuild(root, '.next'), true);
  fs.mkdirSync(path.join(root, 'data'));
  fs.writeFileSync(path.join(root, 'data', 'trade.db'), 'private data is excluded from the build proof');
  assert.equal(checkBuild(root, '.next'), true);

  fs.writeFileSync(buildId, 'different-build');
  assert.equal(checkBuild(root, '.next'), false);
});
