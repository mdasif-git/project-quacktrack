set shell := ["powershell.exe", "-Command"]

venv := "D:/projects/project-quacktrack/.venv-agent"

portal:
    {{venv}}/Scripts/python.exe -m uvicorn portal.main:app --host 0.0.0.0 --port 8085 --reload