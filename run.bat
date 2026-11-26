@echo off
start "StudyFlow Backend" cmd /k ".venv\Scripts\activate && uvicorn server:app --reload"
start "StudyFlow Frontend" cmd /k "cd frontend && npm run dev"
timeout /t 2 >nul
start http://localhost:5173