import { cpSync, mkdirSync, rmSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const root = resolve(here, '..')
const source = resolve(root, 'node_modules/@umoteam/editor-external')
const dest = resolve(root, '../app/static/umo/external')

rmSync(dest, { recursive: true, force: true })
mkdirSync(dest, { recursive: true })
for (const dir of ['libs', 'icons', 'static']) {
  cpSync(resolve(source, dir), resolve(dest, dir), {
    recursive: true,
    filter: (path) => !path.endsWith('.map'),
  })
}
cpSync(
  resolve(root, 'node_modules/@umoteam/editor/LICENSE'),
  resolve(root, '../app/static/umo/LICENSE-UMO-EDITOR')
)
console.log(`External Umo assets copied to ${dest}`)
