from pathlib import Path
import stat


ROOT = Path(__file__).resolve().parents[1]

LAUNCHER = (
    ROOT
    / "scripts"
    / "run-coding-harness-v1"
)


def launcher_text() -> str:
    return LAUNCHER.read_text(
        encoding="utf-8"
    )


def test_production_launcher_exists_and_is_executable():
    assert LAUNCHER.is_file()

    mode = LAUNCHER.stat().st_mode

    assert mode & stat.S_IXUSR


def test_production_launcher_pins_opencode_v1():
    text = launcher_text()

    assert (
        'V1_BIN="$HOME/.opencode/bin/opencode"'
        in text
    )

    assert (
        'EXPECTED_V1_VERSION="1.18.30"'
        in text
    )

    assert (
        'actual_version="$('
        in text
    )


def test_production_launcher_pins_initial_qwen_role_assignment():
    text = launcher_text()

    assert (
        'MODEL_ID="qwen/qwen3-coder-next"'
        in text
    )

    assert (
        'MODEL_REF="$MODEL_PROVIDER/$MODEL_ID"'
        in text
    )

    for variable in (
        "COMPANION_OPENCODE_MODEL",
        "COMPANION_ORCHESTRATOR_MODEL",
        "COMPANION_CODER_MODEL",
        "COMPANION_REVIEWER_MODEL",
        "COMPANION_REPAIR_CODER_MODEL",
    ):
        assert (
            f'{variable}="$MODEL_REF"'
            in text
        )


def test_production_launcher_removes_benchmark_config_overrides():
    text = launcher_text()

    for variable in (
        "OPENCODE_CONFIG",
        "OPENCODE_CONFIG_DIR",
        "OPENCODE_CONFIG_CONTENT",
        "OPENCODE_CLI_CONFIG_CONTENT",
        "OPENCODE_PURE",
        "OPENCODE_DISABLE_PROJECT_CONFIG",
    ):
        assert (
            f"-u {variable}"
            in text
        )


def test_production_launcher_uses_isolated_version_specific_runtime():
    text = launcher_text()

    assert (
        'RUNTIME_ROOT="$HOME/.local/state/'
        'companion-ai/opencode-v1.18.30"'
        in text
    )

    assert (
        'V1_DB="$RUNTIME_ROOT/opencode.sqlite"'
        in text
    )

    assert (
        'OPENCODE_DB="$V1_DB"'
        in text
    )

    assert (
        '${XDG_STATE_HOME:-'
        not in text
    )


def test_production_launcher_overrides_all_xdg_runtime_locations():
    text = launcher_text()

    expected = (
        'XDG_CONFIG_HOME="$PROD_XDG_CONFIG_HOME"',
        'XDG_DATA_HOME="$PROD_XDG_DATA_HOME"',
        'XDG_CACHE_HOME="$PROD_XDG_CACHE_HOME"',
        'XDG_STATE_HOME="$PROD_XDG_STATE_HOME"',
    )

    for value in expected:
        assert value in text


def test_production_launcher_keeps_project_agents_enabled():
    text = launcher_text()

    assert (
        "-u OPENCODE_DISABLE_PROJECT_CONFIG"
        in text
    )

    for agent in (
        "orchestrator",
        "coder",
        "reviewer",
        "repair-coder",
    ):
        assert (
            f'$ROOT/.opencode/agents/$agent.md'
            in text
            or (
                'path="$ROOT/.opencode/agents/$agent.md"'
                in text
            )
        )


def test_production_launcher_has_strix_model_preflight():
    text = launcher_text()

    assert (
        'STRIX_BASE_URL='
        '"http://192.168.1.172:1234/v1"'
        in text
    )

    assert (
        'required_api_model_visible='
        in text
    )

    assert (
        'strix_model_visibility=PASS'
        in text
    )


def test_launcher_check_mode_does_not_invoke_harness():
    text = launcher_text()

    check_position = text.index(
        'if [ "${1:-}" = "--check" ]'
    )

    harness_position = text.index(
        '"$PY" \\\n'
        '            -m harness.cli'
    )

    assert check_position < harness_position


def test_production_launcher_does_not_depend_on_project_opencode_json():
    text = launcher_text()

    assert '$ROOT/opencode.json' not in text

    assert (
        'PROD_OPENCODE_CONFIG='
        '"$RUNTIME_ROOT/opencode-production.json"'
        in text
    )

    assert (
        'OPENCODE_CONFIG_CONTENT='
        '"$PROD_OPENCODE_CONFIG_CONTENT"'
        in text
    )


def test_production_launcher_embeds_strix_qwen_provider_config():
    text = launcher_text()

    assert (
        '"Qwen3 Coder Next 80B Q8"'
        in text
    )

    assert (
        '"@ai-sdk/openai-compatible"'
        in text
    )

    assert (
        '"context": 65536'
        in text
    )

    assert (
        '"output": 8192'
        in text
    )

    assert (
        '"share": "disabled"'
        in text
    )


def test_production_launcher_keeps_project_agent_loading_enabled():
    text = launcher_text()

    assert (
        "-u OPENCODE_DISABLE_PROJECT_CONFIG"
        in text
    )

    assert (
        "OPENCODE_DISABLE_PROJECT_CONFIG="
        not in text
    )
