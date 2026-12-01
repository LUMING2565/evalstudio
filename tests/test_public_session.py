from sqlalchemy import select, func
from evalstudio.db import Dataset, public_session_factory
from evalstudio.core import call_model
import pytest

def test_public_sessions_are_isolated():
    first, second = public_session_factory(), public_session_factory()
    with first() as s:
        s.add(Dataset(name='private workspace', source='Demo'))
        s.commit()
    with second() as s:
        assert s.scalar(select(func.count(Dataset.id))) == 0
    with first() as s:
        assert s.scalar(select(func.count(Dataset.id))) == 1

def test_public_forbids_real_provider(monkeypatch):
    monkeypatch.delenv('EVALSTUDIO_MODE', raising=False)
    monkeypatch.setenv('SECRET_FOR_TEST', 'not-sent')
    with pytest.raises(RuntimeError, match='公开 Demo 禁止'):
        call_model({'provider':'OpenAI-compatible','api_key_env':'SECRET_FOR_TEST','base_url':'https://example.invalid','model_id':'x','temperature':0,'max_tokens':10,'timeout':1}, [])
