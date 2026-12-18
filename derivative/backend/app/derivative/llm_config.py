"""Shared project-root model configuration; never execute .env as code."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse


CONFIG_KEYS = frozenset({'DERIVATIVE_MODEL', 'DERIVATIVE_SIM_MODEL',
                         'OPENAI_API_KEY', 'OPENAI_BASE_URL'})


@dataclass(frozen=True)
class LlmConfig:
    model: str
    api_key: str = field(repr=False)
    base_url: str | None = None


def _read_dotenv(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    if not path.is_file():
        raise ValueError('project .env must be a file')
    values = {}
    for number, raw in enumerate(path.read_text(encoding='utf-8-sig').splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith('#'):
            continue
        if line.startswith('export '):
            line = line[7:].strip()
        if '=' not in line:
            if any(line.startswith(key) for key in CONFIG_KEYS):
                raise ValueError(f'invalid .env assignment on line {number}')
            continue
        key, value = (part.strip() for part in line.split('=', 1))
        if key not in CONFIG_KEYS:
            continue
        if value and value[0] in ('"', "'"):
            if len(value) < 2 or value[-1] != value[0]:
                raise ValueError(f'invalid .env quoting on line {number}')
            value = value[1:-1]
        values[key] = value
    return values


def _required(value: str | None, name: str) -> str:
    if (not value or value.startswith('<') or value.startswith('your-') or '${' in value or
            '\n' in value or '\r' in value):
        raise ValueError(f'{name} is not configured')
    return value


def load_llm_config(project_root: Path, *, environ: Mapping[str, str] | None = None) -> LlmConfig:
    """Load root .env, with process variables taking precedence; never mutate os.environ."""
    root = Path(project_root).resolve()
    local = _read_dotenv(root / '.env')
    process = os.environ if environ is None else environ
    model = (process.get('DERIVATIVE_MODEL') or process.get('DERIVATIVE_SIM_MODEL') or
             local.get('DERIVATIVE_MODEL') or local.get('DERIVATIVE_SIM_MODEL'))
    key = process.get('OPENAI_API_KEY') or local.get('OPENAI_API_KEY')
    base_url = process.get('OPENAI_BASE_URL') or local.get('OPENAI_BASE_URL') or None
    model = _required(model, 'DERIVATIVE_MODEL')
    key = _required(key, 'OPENAI_API_KEY')
    if base_url:
        parsed = urlparse(base_url)
        if parsed.scheme not in ('https', 'http') or not parsed.netloc:
            raise ValueError('OPENAI_BASE_URL must be an HTTP(S) URL')
    return LlmConfig(model, key, base_url)
