@echo off
cd /d "C:\FBA Tool"
echo ============================================ >> digests\runner_log.txt
echo %date% %time% - FBA Daily Run START >> digests\runner_log.txt

echo Step 1: Wide product scan (20 categories, $20-$50)... >> digests\runner_log.txt
python scripts\live_scan.py --budget 500 >> digests\runner_log.txt 2>&1

echo Step 2: Portfolio snapshot (mark-to-market)... >> digests\runner_log.txt
python scripts\daily_runner.py --snapshot-only >> digests\runner_log.txt 2>&1

echo %date% %time% - FBA Daily Run DONE >> digests\runner_log.txt
