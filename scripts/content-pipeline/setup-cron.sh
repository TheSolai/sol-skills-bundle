#!/bin/bash
# Sol AI — Daily Content Cron Setup
# Run this once to set up daily content generation at 8am UK time (07:00 UTC)
# Usage: bash scripts/content-pipeline/setup-cron.sh

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PYTHON_BIN=$(which python3 || which python)

if [ -z "$PYTHON_BIN" ]; then
    echo "❌ Python not found. Install from https://www.python.org/"
    exit 1
fi

# Test dependencies
$PYTHON_BIN -c "import urllib.request; print('urllib: ok')" || { echo "❌ urllib not available"; exit 1; }
$PYTHON_BIN -c "import datetime, json, re; print('stdlib: ok')" || { echo "❌ stdlib modules missing"; exit 1; }

# Optional: check for agentmail (needed for LLM fallback)
$PYTHON_BIN -c "from agentmail import AgentMail; print('agentmail: ok')" 2>/dev/null || echo "⚠️  agentmail not installed (optional — install with: pip install agentmail)"

# Optional: check for local Ollama
curl -s http://localhost:11434/api/tags 2>/dev/null | grep -q '"models"' && echo "✅ Ollama running locally" || echo "⚠️  Ollama not running (optional — install from ollama.ai)"

# Set up crontab entry
CRON_LINE="0 7 * * * cd $SCRIPT_DIR && $PYTHON_BIN run-daily.py >> logs/sol-content.log 2>&1"

# Check if already installed
if crontab -l 2>/dev/null | grep -q "run-daily.py"; then
    echo "✅ Cron job already installed"
    crontab -l | grep run-daily
else
    echo "Installing cron job..."
    (crontab -l 2>/dev/null; echo "$CRON_LINE") | crontab -
    echo "✅ Cron job installed:"
    echo "   $CRON_LINE"
    echo ""
    echo "📋 Current crontab:"
    crontab -l
fi

echo ""
echo "Done! Sol will generate daily content every morning at 8am UK time."
echo "Logs: $SCRIPT_DIR/logs/sol-content.log"
