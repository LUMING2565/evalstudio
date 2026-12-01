import os
from datetime import datetime, timezone
from pathlib import Path
from sqlalchemy import create_engine, String, Text, Float, Integer, ForeignKey, JSON, DateTime
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker
from sqlalchemy.pool import StaticPool
ROOT = Path(__file__).resolve().parent.parent
DB = os.environ.get('EVALSTUDIO_DB', str(ROOT / 'data' / 'evalstudio.db'))
Path(DB).parent.mkdir(parents=True, exist_ok=True)
engine = create_engine('sqlite:///' + DB.replace('\\', '/'), connect_args={'check_same_thread': False})
Session = sessionmaker(engine, expire_on_commit=False)
def now(): return datetime.now(timezone.utc).replace(tzinfo=None)
class Base(DeclarativeBase): pass
class Dataset(Base):
    __tablename__='datasets'
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String, unique=True)
    source: Mapped[str] = mapped_column(String, default='Real')
class DatasetVersion(Base):
    __tablename__='dataset_versions'
    id: Mapped[int] = mapped_column(primary_key=True)
    dataset_id: Mapped[int] = mapped_column(ForeignKey('datasets.id'))
    version: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
class Sample(Base):
    __tablename__='benchmark_samples'
    id: Mapped[int] = mapped_column(primary_key=True)
    version_id: Mapped[int] = mapped_column(ForeignKey('dataset_versions.id'))
    sample_id: Mapped[str] = mapped_column(String)
    category: Mapped[str] = mapped_column(String)
    question: Mapped[str] = mapped_column(Text)
    reference_answer: Mapped[str] = mapped_column(Text)
    rubrics: Mapped[str] = mapped_column(Text)
    difficulty: Mapped[str] = mapped_column(String)
    tags: Mapped[str] = mapped_column(String)
    split: Mapped[str] = mapped_column(String)
class Model(Base):
    __tablename__='model_configs'
    id: Mapped[int] = mapped_column(primary_key=True)
    provider: Mapped[str] = mapped_column(String)
    model_name: Mapped[str] = mapped_column(String)
    model_id: Mapped[str] = mapped_column(String)
    base_url: Mapped[str] = mapped_column(String, default='')
    api_key_env: Mapped[str] = mapped_column(String, default='')
    temperature: Mapped[float] = mapped_column(Float, default=0)
    max_tokens: Mapped[int] = mapped_column(Integer, default=512)
    timeout: Mapped[int] = mapped_column(Integer, default=30)
class Prompt(Base):
    __tablename__='prompt_versions'
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String)
    content: Mapped[str] = mapped_column(Text)
class Task(Base):
    __tablename__='evaluation_tasks'
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String)
    version_id: Mapped[int] = mapped_column(ForeignKey('dataset_versions.id'))
    prompt_id: Mapped[int] = mapped_column(ForeignKey('prompt_versions.id'))
    mode: Mapped[str] = mapped_column(String)
    status: Mapped[str] = mapped_column(String, default='pending')
    source: Mapped[str] = mapped_column(String)
    config: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    execution_time: Mapped[float] = mapped_column(Float, default=0)
class Response(Base):
    __tablename__='model_responses'
    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(ForeignKey('evaluation_tasks.id'))
    sample_id: Mapped[int] = mapped_column(ForeignKey('benchmark_samples.id'))
    model_id: Mapped[int] = mapped_column(ForeignKey('model_configs.id'))
    text: Mapped[str] = mapped_column(Text, default='')
    status: Mapped[str] = mapped_column(String)
    error: Mapped[str] = mapped_column(Text, default='')
    execution_time: Mapped[float] = mapped_column(Float, default=0)
class Judge(Base):
    __tablename__='judge_results'
    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(ForeignKey('evaluation_tasks.id'))
    response_id: Mapped[int] = mapped_column(ForeignKey('model_responses.id'))
    other_response_id: Mapped[int | None] = mapped_column(ForeignKey('model_responses.id'), nullable=True)
    status: Mapped[str] = mapped_column(String)
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    result: Mapped[dict] = mapped_column(JSON, default=dict)
    judge_model_version: Mapped[str] = mapped_column(String, default='rule-v1')
    error: Mapped[str] = mapped_column(Text, default='')
class Review(Base):
    __tablename__='human_reviews'
    id: Mapped[int] = mapped_column(primary_key=True)
    response_id: Mapped[int] = mapped_column(ForeignKey('model_responses.id'))
    other_response_id: Mapped[int | None] = mapped_column(ForeignKey('model_responses.id'), nullable=True)
    scores: Mapped[dict] = mapped_column(JSON)
    comment: Mapped[str] = mapped_column(Text)
    mapping: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
class BadCase(Base):
    __tablename__='bad_cases'
    id: Mapped[int] = mapped_column(primary_key=True)
    response_id: Mapped[int] = mapped_column(ForeignKey('model_responses.id'))
    category: Mapped[str] = mapped_column(String)
    severity: Mapped[str] = mapped_column(String)
    description: Mapped[str] = mapped_column(Text)
    root_cause: Mapped[str] = mapped_column(Text)
    suggestion: Mapped[str] = mapped_column(Text)
    regression: Mapped[bool] = mapped_column(default=False)
def init_db(): Base.metadata.create_all(engine)

def public_session_factory():
    """A private, ephemeral SQLite database for a browser session."""
    memory = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(memory)
    return sessionmaker(memory, expire_on_commit=False)
