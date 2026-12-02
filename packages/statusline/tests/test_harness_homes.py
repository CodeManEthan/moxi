"""Harness home variables statusline reads from the core table."""

from moxi_statusline import detect


def test_sandbox_removes_claudes_variable_from_a_windows_env_without_home():
    env = detect.sandbox(
        {"USERPROFILE": "C:/Users/moxi", "CLAUDE_CONFIG_DIR": "C:/Claude",
         "PATH": "C:/Windows"}, "C:/Throwaway")

    assert env == {"USERPROFILE": "C:/Users/moxi", "PATH": "C:/Windows",
                   "HOME": "C:/Throwaway"}
