import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { isSupportedNodeVersion, SUPPORTED_NODE_RANGE } from './check_node_version.mjs'

test('accepts only Node release lines supported by the locked frontend dependencies', () => {
  for (const version of ['v20.19.0', '20.20.0', '22.12.0', '22.20.0', '24.0.0', '26.15.1']) {
    assert.equal(isSupportedNodeVersion(version), true, version)
  }

  for (const version of ['v20.18.1', '21.7.3', '22.11.0', '23.11.1', '19.9.0', 'invalid']) {
    assert.equal(isSupportedNodeVersion(version), false, version)
  }
})

test('declares the same Node contract in package metadata and both source launchers', () => {
  const packageJson = JSON.parse(readFileSync(new URL('../frontend/package.json', import.meta.url), 'utf8'))
  assert.equal(packageJson.engines.node, SUPPORTED_NODE_RANGE)

  for (const file of ['../dev.sh', '../dev.ps1']) {
    const launcher = readFileSync(new URL(file, import.meta.url), 'utf8')
    assert.match(launcher, /check_node_version.mjs/)
  }
})

test('build and release jobs use Node versions that satisfy the declared range', () => {
  const ci = readFileSync(new URL('../.github/workflows/ci.yml', import.meta.url), 'utf8')
  const release = readFileSync(new URL('../.github/workflows/release.yml', import.meta.url), 'utf8')
  const dockerfile = readFileSync(new URL('../Dockerfile', import.meta.url), 'utf8')
  const dockerignore = readFileSync(new URL('../.dockerignore', import.meta.url), 'utf8')

  assert.match(ci, /node-version: '20.19.0'/)
  assert.match(release, /node-version: '20.19.0'/)
  assert.match(dockerfile, /node:22-alpine AS frontend-builder/)
  assert.match(dockerfile, /COPY scripts\/check_node_version.mjs/)
  assert.match(dockerignore, /!scripts\/check_node_version.mjs/)
})
