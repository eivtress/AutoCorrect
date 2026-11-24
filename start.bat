@echo off
cd /d "%~dp0"
where python >nul 2>nul || (echo Python er ikke installert. Hent det fra python.org og huk av "Add Python to PATH". & pause & exit /b 1)
python -m autokorrektur
pause
