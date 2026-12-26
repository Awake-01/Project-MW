#!/usr/bin/env bash
# build.sh —— 本地/CI 通用构建脚本
#   1. 用 javascript-obfuscator 将 script-src.js 混淆为 script.js
#   2. 计算 index.html（含占位符版本）的 SHA-256，等长注入指纹占位符
set -euo pipefail
cd "$(dirname "$0")"

OBFUSCATOR="${OBFUSCATOR:-javascript-obfuscator}"
if ! command -v "$OBFUSCATOR" >/dev/null 2>&1; then
  OBFUSCATOR="npx --yes javascript-obfuscator"
fi

$OBFUSCATOR script-src.js \
  --output script.js \
  --compact true \
  --control-flow-flattening true \
  --control-flow-flattening-threshold 0.65 \
  --dead-code-injection true \
  --dead-code-injection-threshold 0.2 \
  --string-array true \
  --string-array-encoding rc4 \
  --string-array-threshold 0.75 \
  --identifier-names-generator mangled \
  --rename-globals false \
  --self-defending false \
  --debug-protection false

# ---- 注入入口页完整性指纹 (fp.js) ----
python3 - <<'EOF'
import hashlib, re

SLOT = '<!--FP-->'
FMT  = '<script src="fp.js"></script>'

def js_strip(t):
    return re.sub(r'<script src="fp\.js"></script>', SLOT, t)

raw = js_strip(open('index.html', encoding='utf-8').read())
assert raw.count(SLOT) == 1, 'FP slot missing or duplicated'

X = '0'*64
for _ in range(50):
    nxt = hashlib.sha256(js_strip(raw.replace(SLOT, FMT)).encode()).hexdigest()
    if nxt == X:
        break
    X = nxt
else:
    raise SystemExit('fp fixpoint not found')

open('fp.js','w',encoding='utf-8').write('window.__PAGE_FP__="%s";\n' % X)
open('index.html','w',encoding='utf-8').write(raw.replace(SLOT, FMT))

data = open('index.html', encoding='utf-8').read()
emb = re.search(r'__PAGE_FP__="([0-9a-f]{64})"', open('fp.js').read()).group(1)
assert hashlib.sha256(js_strip(data).encode()).hexdigest() == emb, 'page fingerprint mismatch'
print('fp.js injected & verified:', emb)
EOF

echo "build done."
