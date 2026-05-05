import { spawn } from 'node:child_process'
import process from 'node:process'
import path from 'node:path'
import net from 'node:net'

const root = process.cwd()
const isWindows = process.platform === 'win32'
const frontendCommand = isWindows ? 'npm.cmd' : 'npm'
const pythonCandidates = [
  ...(process.env.PYTHON ? [process.env.PYTHON] : []),
  ...(isWindows ? ['py', 'python'] : ['python3', 'python']),
]
const children = []
let keepAliveTimer = null

function isPortOpen(port, host = '127.0.0.1') {
  return new Promise((resolve) => {
    const socket = net.createConnection({ port, host })
    socket.once('connect', () => {
      socket.destroy()
      resolve(true)
    })
    socket.once('error', () => resolve(false))
    socket.setTimeout(650, () => {
      socket.destroy()
      resolve(false)
    })
  })
}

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

async function startFrontend() {
  if (await isPortOpen(1420)) {
    console.log('[frontend] Reusing existing Vite server on port 1420.')
    return
  }

  const child = createChild(frontendCommand, ['run', 'dev'], path.join(root, 'frontend'))

  child.on('error', (error) => {
    console.error(`[frontend] failed to start: ${error.message}`)
    shutdown(1)
  })

  registerChild('frontend', child)
}

async function startBackend(candidates) {
  if (await isPortOpen(8000)) {
    console.log('[backend] Reusing existing backend on port 8000.')
    return
  }

  const [command, ...rest] = candidates
  if (!command) {
    console.error('[backend] No Python executable found. Set PYTHON in your environment if needed.')
    shutdown(1)
    return
  }

  const backendArgs = ['-m', 'uvicorn', 'main:app', '--host', '127.0.0.1', '--port', '8000']
  if (String(process.env.CTRL_YOU_BACKEND_RELOAD || '').toLowerCase() === 'true') {
    backendArgs.push('--reload')
  }

  const child = createChild(command, backendArgs, path.join(root, 'backend'))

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
  if (keepAliveTimer) {
    clearInterval(keepAliveTimer)
  }
  for (const child of children) {
    if (!child.killed) {
      child.kill('SIGTERM')
    }
  }
  process.exit(code)
}

await startFrontend()
await startBackend(pythonCandidates)

if (children.length === 0) {
  keepAliveTimer = setInterval(() => {}, 60_000)
}

process.on('SIGINT', () => shutdown(0))
process.on('SIGTERM', () => shutdown(0))
