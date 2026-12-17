const fs = require('node:fs');
const path = require('node:path');
const esbuild = require('esbuild');

const result = esbuild.buildSync({
  entryPoints: ['vscode/extension.js'],
  outfile: 'dist/extension.js',
  platform: 'node',
  target: 'node16',
  external: ['vscode'],
  bundle: true,
  metafile: true,
});

// Ship the license of each package actually included in the client bundle.
const notices = new Map();
for (const input of Object.keys(result.metafile.inputs)) {
  if (!input.startsWith('node_modules/')) continue;
  let dir = path.dirname(input);
  while (!fs.existsSync(path.join(dir, 'package.json'))) {
    dir = path.dirname(dir);
  }
  const pkg = JSON.parse(fs.readFileSync(path.join(dir, 'package.json'), 'utf8'));
  if (notices.has(pkg.name)) continue;
  const license = fs.readdirSync(dir).find(name => /^licen[sc]e(\..*)?$/i.test(name));
  if (!license) throw new Error('Missing license in ' + dir);
  notices.set(pkg.name, pkg.name + ' ' + pkg.version + '\n' + fs.readFileSync(path.join(dir, license), 'utf8'));
}
fs.writeFileSync('dist/THIRD-PARTY-NOTICES.txt', [...notices.values()].join('\n\n'));
