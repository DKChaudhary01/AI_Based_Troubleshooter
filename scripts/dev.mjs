import { spawn } from 'node:child_process'
import process from 'node:process'
import path from 'node:path'

const root = process.cwd()
const isWindows = process.platform === 'win32'
const frontendCommand = isWindows ? 'npm.cmd' : 'npm'
const pythonCandidates = [
  ...(process.env.PYTHON ? [process.env.PYTHON] : []),
  ...(isWindows ? ['py', 'python'] : ['python3', 'python']),
]
const children = []

function registerChild(name, child) {
  child.on('exit', (code) => {
    if (code === 0 || code === null) {
      return
    }
    console.error(`[${name}] exited with code ${code}`)
    shutdown(code)
  })

  children.push(child)
  return child
}

function createChild(command, args, cwd) {
  return spawn(command, args, {
    cwd,
    stdio: 'inherit',
    shell: isWindows,
    env: process.env,
  })
}

function startFrontend() {
  const child = createChild(frontendCommand, ['run', 'dev'], path.join(root, 'frontend'))

  child.on('error', (error) => {
    console.error(`[frontend] failed to start: ${error.message}`)
    shutdown(1)
  })

  registerChild('frontend', child)
}

function startBackend(candidates) {
  const [command, ...rest] = candidates
  if (!command) {
    console.error('[backend] No Python executable found. Set PYTHON in your environment if needed.')
    shutdown(1)
    return
  }

  const child = createChild(command, ['-m', 'uvicorn', 'main:app', '--host', '127.0.0.1', '--port', '8000', '--reload'], path.join(root, 'backend'))

  child.on('error', (error) => {
    if (error.code === 'ENOENT' && rest.length > 0) {
      startBackend(rest)
      return
    }
    console.error(`[backend] failed to start: ${error.message}`)
    shutdown(1)
  })

  registerChild('backend', child)
}

function shutdown(code = 0) {
  for (const child of children) {
    if (!child.killed) {
      child.kill('SIGTERM')
    }
  }
  process.exit(code)
}

startFrontend()
startBackend(pythonCandidates)

process.on('SIGINT', () => shutdown(0))
process.on('SIGTERM', () => shutdown(0))
