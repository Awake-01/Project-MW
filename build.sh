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

# ---- 注入入口页完整性指纹 ----
# 思路：index.html 预留一行注释 <!--FP-->，构建时替换为
#   <script>window.__PAGE_FP__="<sha256>";</script>
# 浏览器端 script.js 抓取页面、剥离该行后重算哈希并与内嵌值比对。
python3 - <<'EOF'
import hashlib, re

SLOT = '<!--FP-->'
FMT  = '<script>window.__PAGE_FP__="%s";</script>'

raw = open('index.html', encoding='utf-8').read()
# 幂等：若已注入过，先还原为插槽
raw = re.sub(r'<script>window\.__PAGE_FP__="[^"]*";</script>', SLOT, raw)
assert raw.count(SLOT) == 1, 'FP slot missing or duplicated'

X = '0'*64
for _ in range(50):
    nxt = hashlib.sha256((raw.replace(SLOT, FMT % X)).encode()).hexdigest()
    if nxt == X:
        break
    X = nxt
else:
    raise SystemExit('fp fixpoint not found')

open('index.html','w',encoding='utf-8').write(raw.replace(SLOT, FMT % X))

# 验证浏览器端算法：读取 -> 剥离 FP 行 -> 补回插槽 -> 哈希应等于内嵌值
data = open('index.html', encoding='utf-8').read()
emb = re.search(r'__PAGE_FP__="([0-9a-f]{64})"', data).group(1)
stripped = re.sub(r'<script>window\.__PAGE_FP__="[^"]*";</script>', SLOT, data)
act = hashlib.sha256(stripped.encode()).hexdigest()
assert emb == act, 'page fingerprint mismatch'
print('index.html fingerprint injected & verified:', act)
EOF

echo "build done."
