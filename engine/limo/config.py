import shutil
import tempfile
from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, BaseModel, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]
# Commands that start servers on fixed ports (e2e): one at a time across runs (ports are machine-wide)
EXCLUSIVE_COMMANDS = r"playwright|e2e|\bmise (?:run )?test(?![\w:-])"


class EngineSettings(BaseModel):
    """Engine settings from `.env` / `LIMO_*` (read-only; a change needs an engine restart)."""

    github_token_set: bool
    gitlab_auth: Literal["token", "glab", "none"]  # GITLAB_TOKEN, or every GitLab call through the glab CLI
    anthropic_key_set: bool
    agent_backend: str
    max_concurrent_tickets: int
    max_active_tickets: int
    max_turns: int
    command_timeout_s: float
    run_timeout_s: float
    data_dir: str


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="LIMO_", env_file=REPO_ROOT / ".env", extra="ignore")

    data_dir: Path = REPO_ROOT / ".factory"
    skills_dir: Path = REPO_ROOT / "skills"
    scripts_dir: Path = REPO_ROOT / "scripts"
    command_timeout_s: float = 1800.0  # one command (a full test suite); git and host calls too
    run_timeout_s: float = 7200.0  # one agent session
    max_concurrent_tickets: int = Field(default=2, ge=1)  # agent runs at the same time (ADR-11)
    max_active_tickets: int = Field(default=1, ge=1)  # tickets under way before a re-plan waits (not builds)
    # run_command calls matching this regex wait for one another (fixed e2e ports); "" turns it off
    exclusive_commands: str = EXCLUSIVE_COMMANDS
    # Tickets wait until their requirement document's MR is merged before plan (off: planned once queued).
    wait_for_requirement_merge: bool = False
    # Verify + Close stages after Build (off: Build applies the doc updates, then the MR opens and review
    # comments go back to Build)
    verify_stage: bool = False
    # QA before the first push of a change: an agent uses it (HTTP calls, a browser with video) and a person
    # approves the proof before the ticket's first MR opens; fix passes get QA too, with no approval
    qa_stage: bool = True
    # The user guide follows the change, after QA (its Settings switch wins over this default)
    docs_stage: bool = True
    review_round_limit: int = Field(default=5, ge=0)  # MR review rounds before a person decides; 0: no limit
    review_after_pipeline: bool = True  # ask reviewers once the MR's pipeline passed (repos with CI)
    # New MR feedback (review comments, a red pipeline) goes to the resolver before any fix pass: it decides
    # what it needs (a fix pass with its note, an answer on the MR, the failed jobs again, a person) and the
    # model Build runs with next
    triage_feedback: bool = True
    approval_attempt_limit: int = 3  # Manual mode: a reject at this stage attempt escalates (ADR-20)
    anthropic_api_key: SecretStr | None = Field(
        default=None, validation_alias=AliasChoices("ANTHROPIC_API_KEY", "anthropic_api_key")
    )
    default_model: str = "claude-opus-5-5"
    agent_models: dict[str, str] = {
        "spec": "claude-sonnet-5-5",
        "build": "claude-haiku-5-5",
        "verify": "claude-sonnet-5-5",
        "close": "claude-sonnet-5-5",
        "guide": "claude-haiku-5-5",  # the production check guide of a done requirement: short, cheap
        "auditor": "claude-sonnet-5-5",  # token audit of a ticket or requirement: reasons over numbers
        "qa": "claude-sonnet-5-5",
        "docs": "claude-sonnet-5-5",
        "triage": "claude-sonnet-5-5",  # one-shot judge of new MR feedback; Opus (resolver) only when unsure
    }
    # Build model per ticket by the plan's `complexity:` (a human can still pick another on the ticket)
    build_models: dict[str, str] = {
        "low": "claude-haiku-5-5",
        "medium": "claude-sonnet-5",
        "high": "claude-opus-4-8",
    }
    max_turns: int = 50
    build_window_steps: int = Field(default=10, ge=0)  # plan steps per build session; 0: one session
    context_audit: bool = True  # record agent session transcripts (ADR-22); switchable at /api/context-audit
    transcript_days: int = Field(default=30, ge=1)  # transcripts older than this are deleted at start
    default_ticket_budget: float = 10.0
    default_agent_budget: float = 5.0
    github_token: SecretStr | None = Field(
        default=None, validation_alias=AliasChoices("GITHUB_TOKEN", "github_token")
    )
    gitlab_token: SecretStr | None = Field(
        default=None, validation_alias=AliasChoices("GITLAB_TOKEN", "gitlab_token")
    )
    gitlab_client: Literal["auto", "glab", "token"] = "auto"  # auto: GITLAB_TOKEN when set, else glab
    glab_bin: str = "glab"
    github_api_url: str = "https://api.github.com"
    gitlab_api_url: str | None = None  # None: https://<server of the repo's git URL>/api/v4
    host_timeout_s: float = 10.0
    sse_heartbeat_s: float = 15.0
    runner_tick_s: float = 2.0
    runner_on_start: bool = (
        True  # the runner switch is on when the engine starts (LIMO_RUNNER_ON_START=false: off)
    )
    host_poll_s: float = 180.0
    agent_backend: Literal["claude-cli", "api"] = "claude-cli"
    claude_bin: str = "claude"
    claude_auth: Literal["login", "api_key"] = "login"  # until set on the Settings page (ADR-23)
    claude_settings: Path | None = None  # None: $CLAUDE_CONFIG_DIR or ~/.claude, then settings.json
    engine_url: str = "http://127.0.0.1:8700"
    agent_cwd: Path = Path(tempfile.gettempdir()) / "limo-agent"

    def gitlab_auth(self) -> Literal["token", "glab", "none"]:
        """How GitLab is reached: `LIMO_GITLAB_CLIENT` glab or token, else the token when set, else glab
        when it is installed."""
        if self.gitlab_client == "glab":
            return "glab"
        if self.gitlab_token is not None or self.gitlab_client == "token":
            return "token" if self.gitlab_token is not None else "none"
        return "glab" if shutil.which(self.glab_bin) is not None else "none"

    def public_view(self) -> "EngineSettings":
        """What the Settings page shows: which tokens are set (never their values) and the run limits."""
        return EngineSettings(
            github_token_set=self.github_token is not None,
            gitlab_auth=self.gitlab_auth(),
            anthropic_key_set=self.anthropic_api_key is not None,
            agent_backend=self.agent_backend,
            max_concurrent_tickets=self.max_concurrent_tickets,
            max_active_tickets=self.max_active_tickets,
            max_turns=self.max_turns,
            command_timeout_s=self.command_timeout_s,
            run_timeout_s=self.run_timeout_s,
            data_dir=str(self.data_dir),
        )

    def model_for(self, agent: str) -> str:
        """Default model of an agent unless set from the UI/API: `agent_models`, else `default_model`."""
        return self.agent_models.get(agent, self.default_model)

    @property
    def db_path(self) -> Path:
        return self.data_dir / "state.db"

    @property
    def workspaces_dir(self) -> Path:
        return self.data_dir / "workspaces"

    @property
    def repos_dir(self) -> Path:
        """A project's repos beyond its own clone: `<repos_dir>/<project>/<repo>`."""
        return self.data_dir / "repos"

    @property
    def views_dir(self) -> Path:
        """Multi-repo plan views: `<views_dir>/<project>/<ticket>` (links to work/ and to each repo)."""
        return self.data_dir / "views"

    @property
    def transcripts_dir(self) -> Path:
        """Context-audit transcripts, one `<run_id>.jsonl` per run."""
        return self.data_dir / "transcripts"

    @property
    def architecture_dir(self) -> Path:
        """A worktree per repo on its open architecture branch: `<architecture_dir>/<project id>/<repo>`."""
        return self.data_dir / "architecture"

    @property
    def tickets_dir(self) -> Path:
        """One git worktree per active ticket: `<tickets_dir>/<project>/<ticket>`."""
        return self.data_dir / "tickets"
