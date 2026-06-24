#!/bin/sh
# 将 UI UX Pro Max skill 同步到本机各 Cursor 技能目录
# 来源: https://github.com/nextlevelbuilder/ui-ux-pro-max-skill

set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SRC="$ROOT/.cursor/skills/ui-ux-pro-max"
GLOBAL="$HOME/.cursor/skills/ui-ux-pro-max"

if [ ! -d "$SRC" ]; then
  echo "未找到项目 skill: $SRC"
  echo "请先确保 .cursor/skills/ui-ux-pro-max 存在"
  exit 1
fi

mkdir -p "$HOME/.cursor/skills"
rm -rf "$GLOBAL"
cp -R "$SRC" "$GLOBAL"

echo "已同步到: $GLOBAL"
echo "项目内:   $SRC"
echo ""
echo "生成设计系统:"
echo "  python3 $SRC/scripts/search.py \"B2B SaaS dashboard\" --design-system -p \"智能标书平台\""
