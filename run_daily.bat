@echo off
cd /d "C:\FBA Tool"
echo %date% %time% - Running daily snapshot... >> digests\runner_log.txt
python scripts\daily_runner.py --snapshot-only >> digests\runner_log.txt 2>&1
echo %date% %time% - Done. >> digests\runner_log.txt
