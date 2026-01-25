#!/bin/bash
# Code Rabbit - Quick Review Script for Merlin

echo "====================================="
echo "CODE RABBIT - Pending Changes Review"
echo "====================================="
echo ""

echo "📁 Working Directory: $(pwd)"
echo "🌿 Current Branch: $(git branch --show-current)"
echo ""

echo "📝 Staged Changes (Ready for Commit):"
echo "----------------------------------------"
git diff --cached --stat
echo ""

echo "🔍 Detailed Diff:"
echo "----------------------------------------"
git diff --cached
echo ""

echo "✅ Ready to commit? Run: git commit -m 'your message'"
echo "📤 Ready to push? Run: git push origin feature/bol-pod-capture"
