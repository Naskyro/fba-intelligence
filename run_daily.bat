@echo off
cd /d "C:\FBA Tool"
python scripts\daily_runner.py >> digests\runner_log.txt 2>&1
echo Daily run complete: %date% %time% >> digests\runner_log.txt
