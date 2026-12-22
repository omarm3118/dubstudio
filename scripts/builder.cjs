// Installer configuration for Windows (one-click NSIS) and macOS (drag-to-install DMG).
const path = require('path'), runtime = process.env.DUBSTUDIO_BUILD_RUNTIME || path.join(__dirname, '../.dev/runtime')
module.exports = {
  appId: 'studio.dub.app', productName: 'DubStudio', copyright: 'DubStudio', compression: 'normal',
  ...(process.env.DUBSTUDIO_ELECTRON ? { electronDist: process.env.DUBSTUDIO_ELECTRON } : {}),
  directories: { output: process.env.DUBSTUDIO_OUT || 'out', buildResources: 'assets/build' },
  files: ['app/**/*', 'package.json', '!node_modules/**/*'], asar: true, npmRebuild: false, electronLanguages: ['en-US', 'ar', 'en', 'en-GB'],
  extraResources: [
    { from: runtime, to: 'runtime', filter: ['**/*', '!**/__pycache__/**', '!python/Scripts/**', '!python/include/**', '!python/libs/**', '!python/Lib/test/**', '!python/Lib/idlelib/**', '!python/Lib/turtledemo/**', '!python/Lib/ensurepip/**', '!python/tcl/**', '!python/Lib/lib2to3/**', '!python/Lib/tkinter/**', '!**/*.{pyi,h,f,f90}', '!**/site-packages/onnxruntime/{transformers,quantization,tools,datasets}/**', '!**/site-packages/numpy/**/tests/**', '!**/tests/data/**', '!python/Lib/site-packages/mutagen/**', '!python/Lib/site-packages/mutagen-*/**', '!llama/llama-{batched-bench,bench,cli,completion,connect,fit-params,gemma3-cli,gguf-split,imatrix,llava-cli,minicpmv-cli,mtmd-cli,mtmd-debug,perplexity,quantize,qwen2vl-cli,results,tokenize,tts}.exe', '!llama/llama.exe', '!llama/ggml-rpc-server.exe'] },
    { from: 'engine', to: 'engine', filter: ['**/*', '!**/__pycache__/**', '!tests/**'] }, { from: 'ui/dist', to: 'ui' }, { from: 'docs/THIRD_PARTY.md', to: 'THIRD_PARTY.md' }],
  win: { target: [{ target: 'nsis', arch: ['x64'] }], icon: 'assets/build/icon.png' },
  nsis: { oneClick: true, perMachine: false, createDesktopShortcut: true, createStartMenuShortcut: true, deleteAppDataOnUninstall: false, runAfterFinish: true, artifactName: 'DubStudio-Setup-${version}.${ext}', differentialPackage: false },
  mac: { target: [{ target: 'dmg', arch: ['arm64'] }], icon: 'assets/build/icon-mac.png', category: 'public.app-category.video', minimumSystemVersion: '13.0', hardenedRuntime: true, gatekeeperAssess: false, entitlements: 'assets/build/entitlements.plist', entitlementsInherit: 'assets/build/entitlements.plist', identity: process.env.CSC_LINK ? undefined : '-' },
  dmg: { artifactName: 'DubStudio-${version}-${arch}.${ext}' }, publish: null,
}
