import { pathToFileURL } from 'node:url'

export const SUPPORTED_NODE_RANGE = '^20.19.0 || ^22.12.0 || >=24.0.0'

export function isSupportedNodeVersion(version) {
  const match = /^v?(\d+)\.(\d+)\.(\d+)$/.exec(version)
  if (!match) return false

  const major = Number(match[1])
  const minor = Number(match[2])
  return (major === 20 && minor >= 19) || (major === 22 && minor >= 12) || major >= 24
}

function main() {
  if (isSupportedNodeVersion(process.version)) return

  console.error(
    '[node] 当前 Node.js ' + process.version + ' 不受支持。请使用 Node.js ' + SUPPORTED_NODE_RANGE + '。',
  )
  process.exitCode = 1
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) main()
