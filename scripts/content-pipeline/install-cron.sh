#!/bin/bash
# Sol AI — Install Cron Job
# Run this ONCE to set up daily content generation at 8am UK time (07:00 UTC)
# macOS cron setup

CRON_ENTRY="0 7 * * * cd /Users/amre/Projects/sol-skills-bundle/scripts/content-pipeline && /opt/homebrew/bin/python3 run-daily.py >> logs/sol-content.log 2>&1"

echo "Installing Sol AI daily content cron job..."
echo "Entry: $CRON_ENTRY"
echo ""

# Backup existing crontab
crontab -l > /tmp/sol-ai-crontab-backup.txt 2>/dev/null
echo "Backed up existing crontab to /tmp/sol-ai-crontab-backup.txt"

# Remove any existing Sol AI cron entries
(crontab -l 2>/dev/null | grep -v "run-daily.py"; echo "$CRON_ENTRY") | crontab - 2>/dev/null

# Verify
echo ""
echo "Current crontab:"
crontab -l | grep -v "^#" | grep -v "^$" || echo "(empty)"

echo ""
echo "✅ Done! Sol will generate content every morning at 8am UK time."
echo "Logs: /Users/amre/Projects/sol-skills-bundle/scripts/content-pipeline/logs/sol-content.log"
echo ""
echo "To remove: crontab -l | grep -v 'run-daily.py' | crontab -"
