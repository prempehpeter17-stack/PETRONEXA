from pathlib import Path


def test_all_project_python_files_parse():
    project_root = Path(__file__).resolve().parents[1]
    excluded = {".venv", "venv", "__pycache__"}
    for source in project_root.rglob("*.py"):
        if any(part in excluded for part in source.parts):
            continue
        compile(source.read_text(encoding="utf-8"), str(source), "exec")
