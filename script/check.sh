#!/usr/bin/env bash
# 構文チェック（CI とローカルで共通）: firmware の Ruby、CAD の Python、controller の HTML/JS
set -euo pipefail
cd "$(dirname "$0")/.."

echo "== firmware (ruby -wc)"
for f in firmware/*.rb; do
  ruby -wc "$f"
done

echo "== cad (python ast.parse)"
for f in cad/*/*.py; do
  python3 -c 'import ast, sys; ast.parse(open(sys.argv[1], encoding="utf-8").read(), sys.argv[1])' "$f"
  echo "$f: Syntax OK"
done

echo "== controller (HTML 構造 + inline script を node --check)"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
for f in controller/*.html; do
  ruby -e '
    src = File.read(ARGV[0], encoding: "UTF-8")
    %w[html head body script].each do |tag|
      open_n  = src.scan(/<#{tag}[\s>]/i).size
      close_n = src.scan(%r{</#{tag}>}i).size
      abort "#{ARGV[0]}: <#{tag}> が #{open_n} 個、</#{tag}> が #{close_n} 個で対応していません" if open_n != close_n
    end
    scripts = src.scan(%r{<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>}mi).flatten
    abort "#{ARGV[0]}: inline script が見つかりません" if scripts.empty?
    scripts.each_with_index do |js, i|
      File.write(File.join(ARGV[1], "#{File.basename(ARGV[0], ".html")}-#{i}.js"), js)
    end
    puts "#{ARGV[0]}: HTML OK (inline script #{scripts.size} 個)"
  ' "$f" "$tmp"
done
for js in "$tmp"/*.js; do
  node --check "$js"
done
echo "controller: JS Syntax OK"
