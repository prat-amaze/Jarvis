import json
from pathlib import Path
from config import settings

LINK_PLACEHOLDERS = {
    "portfolio": "",
    "email": "",
    "linkedin": "",
    "github": "",
    "leetcode": "",
    "blogspace": "",
}

project_root = Path(__file__).resolve().parents[2]
vault_root= project_root / "vault"


def create_links_json(links: dict[str, str] = LINK_PLACEHOLDERS) -> Path:
    target_path = vault_root / "links.json"
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(json.dumps(links, indent=4), encoding="utf-8")
    return target_path


def create_prompts_json() -> Path:
    target_path = vault_root / "prompts.json"
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(json.dumps({}, indent=4), encoding="utf-8")
    return target_path