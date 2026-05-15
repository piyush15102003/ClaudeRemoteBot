from __future__ import annotations

import pytest

from src.config import RulesConfig
from src.models import ToolMode
from src.rules import _build_match_strings, _is_outside_cwd, classify_tool


@pytest.fixture
def default_rules() -> RulesConfig:
    return RulesConfig(
        approval_required=[
            r"^rm\s",
            r"\.env",
            r"git push --force",
            r"git push.*--force",
            r"node_modules.*rm|rm.*node_modules",
            r"DROP\s+TABLE",
            r"DELETE\s+FROM",
            r"TRUNCATE",
        ],
        visibility_only=[".*"],
    )


# ── classify_tool tests ──────────────────────────────────────────────


class TestClassifyTool:
    def test_rm_requires_approval(self, default_rules: RulesConfig) -> None:
        result = classify_tool("Bash", {"command": "rm -rf /tmp/build"}, "/project", default_rules)
        assert result == ToolMode.APPROVAL

    def test_rm_single_file_requires_approval(self, default_rules: RulesConfig) -> None:
        result = classify_tool("Bash", {"command": "rm somefile.txt"}, "/project", default_rules)
        assert result == ToolMode.APPROVAL

    def test_ls_is_visibility(self, default_rules: RulesConfig) -> None:
        result = classify_tool("Bash", {"command": "ls -la"}, "/project", default_rules)
        assert result == ToolMode.VISIBILITY

    def test_npm_install_is_visibility(self, default_rules: RulesConfig) -> None:
        result = classify_tool("Bash", {"command": "npm install express"}, "/project", default_rules)
        assert result == ToolMode.VISIBILITY

    def test_git_push_force_requires_approval(self, default_rules: RulesConfig) -> None:
        result = classify_tool(
            "Bash", {"command": "git push --force origin main"}, "/project", default_rules
        )
        assert result == ToolMode.APPROVAL

    def test_git_push_normal_is_visibility(self, default_rules: RulesConfig) -> None:
        result = classify_tool(
            "Bash", {"command": "git push origin main"}, "/project", default_rules
        )
        assert result == ToolMode.VISIBILITY

    def test_env_file_read_requires_approval(self, default_rules: RulesConfig) -> None:
        result = classify_tool("Read", {"file_path": "/project/.env"}, "/project", default_rules)
        assert result == ToolMode.APPROVAL

    def test_env_local_write_requires_approval(self, default_rules: RulesConfig) -> None:
        result = classify_tool(
            "Write", {"file_path": "/project/.env.local"}, "/project", default_rules
        )
        assert result == ToolMode.APPROVAL

    def test_normal_file_read_is_visibility(self, default_rules: RulesConfig) -> None:
        result = classify_tool(
            "Read", {"file_path": "/project/src/main.py"}, "/project", default_rules
        )
        assert result == ToolMode.VISIBILITY

    def test_drop_table_requires_approval(self, default_rules: RulesConfig) -> None:
        result = classify_tool(
            "Bash", {"command": "psql -c 'DROP TABLE users'"}, "/project", default_rules
        )
        assert result == ToolMode.APPROVAL

    def test_delete_from_requires_approval(self, default_rules: RulesConfig) -> None:
        result = classify_tool(
            "Bash",
            {"command": "mysql -e 'DELETE FROM users WHERE id=1'"},
            "/project",
            default_rules,
        )
        assert result == ToolMode.APPROVAL

    def test_truncate_requires_approval(self, default_rules: RulesConfig) -> None:
        result = classify_tool(
            "Bash", {"command": "psql -c 'TRUNCATE users'"}, "/project", default_rules
        )
        assert result == ToolMode.APPROVAL

    def test_node_modules_rm_requires_approval(self, default_rules: RulesConfig) -> None:
        result = classify_tool(
            "Bash", {"command": "rm -rf node_modules"}, "/project", default_rules
        )
        assert result == ToolMode.APPROVAL

    def test_grep_is_visibility(self, default_rules: RulesConfig) -> None:
        result = classify_tool(
            "Grep", {"pattern": "TODO", "path": "/project"}, "/project", default_rules
        )
        assert result == ToolMode.VISIBILITY

    def test_edit_normal_file_is_visibility(self, default_rules: RulesConfig) -> None:
        result = classify_tool(
            "Edit",
            {"file_path": "/project/src/main.py", "old_string": "foo", "new_string": "bar"},
            "/project",
            default_rules,
        )
        assert result == ToolMode.VISIBILITY

    def test_empty_rules_defaults_to_visibility(self) -> None:
        rules = RulesConfig(approval_required=[], visibility_only=[".*"])
        result = classify_tool("Bash", {"command": "rm -rf /"}, "/project", rules)
        assert result == ToolMode.VISIBILITY

    def test_case_insensitive_matching(self, default_rules: RulesConfig) -> None:
        result = classify_tool(
            "Bash", {"command": "psql -c 'drop table users'"}, "/project", default_rules
        )
        assert result == ToolMode.APPROVAL


# ── _build_match_strings tests ───────────────────────────────────────


class TestBuildMatchStrings:
    def test_bash_produces_composite_and_raw(self) -> None:
        strings = _build_match_strings("Bash", {"command": "ls -la"})
        assert "Bash ls -la" in strings
        assert "ls -la" in strings

    def test_read_produces_composite_and_path(self) -> None:
        strings = _build_match_strings("Read", {"file_path": "/tmp/x.txt"})
        assert "Read /tmp/x.txt" in strings
        assert "/tmp/x.txt" in strings

    def test_edit_includes_old_new(self) -> None:
        strings = _build_match_strings(
            "Edit", {"file_path": "f.py", "old_string": "a", "new_string": "b"}
        )
        assert any("a" in s and "b" in s for s in strings)


# ── _is_outside_cwd tests ────────────────────────────────────────────


class TestIsOutsideCwd:
    def test_no_file_path_returns_false(self) -> None:
        assert not _is_outside_cwd({"command": "ls"}, "/project")

    def test_empty_cwd_returns_false(self) -> None:
        assert not _is_outside_cwd({"file_path": "/tmp/x"}, "")
