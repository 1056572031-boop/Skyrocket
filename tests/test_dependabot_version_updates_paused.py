# -*- coding: utf-8 -*-
"""Dependabot 只许再开安全更新，不许再开普通版本申请。

2026-10-15 至 2026-12-11 的 18 张申请全部未合并。pip 只改 requirements.txt，
锁定文件对不上，审计直接失败。Actions 在公开仓能跑过全量回归，仍被手工钉针脚
取代，变基期间把同一套回归重复跑了四次。私有仓与公开仓共用这一份配置，
不能只关一边。

安全更新走另一条限额，不受 open-pull-requests-limit 控制，所以这里把限额
写成 0 不会把安全更新一起关掉。测试锁住的是「三个生态的版本申请都停着」，
不是「仓库里再也不会出现 Dependabot」。
"""
from __future__ import annotations

import pathlib
import unittest

from tests._base import SFCase

ROOT = pathlib.Path(__file__).resolve().parents[1]
CONFIG = ROOT / ".github" / "dependabot.yml"


def _blocks(text: str) -> dict[str, dict[str, object]]:
    found: dict[str, dict[str, object]] = {}
    current: str | None = None
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("- package-ecosystem:"):
            current = line.split(":", 1)[1].strip()
            found[current] = {"limit": None, "directory": None, "rebase": None, "body": []}
            continue
        if current is None or line.startswith("#"):
            if current is not None:
                found[current]["body"].append(line)
            continue
        if line.startswith("open-pull-requests-limit:"):
            found[current]["limit"] = int(line.split(":", 1)[1].strip())
        elif line.startswith("rebase-strategy:"):
            found[current]["rebase"] = line.split(":", 1)[1].strip()
        elif line.startswith("directory:"):
            found[current]["directory"] = line.split(":", 1)[1].strip()
        else:
            found[current]["body"].append(line)
    return found


class DependabotVersionUpdatesPaused(SFCase):
    def setUp(self):
        super().setUp()
        self.text = CONFIG.read_text(encoding="utf-8")
        self.blocks = _blocks(self.text)

    def test_only_the_three_known_ecosystems_are_configured(self):
        self.assertEqual(
            set(self.blocks),
            {"github-actions", "pip", "npm"},
        )

    def test_every_version_update_limit_is_zero(self):
        self.assertNotIn("open-pull-requests-limit: 5", self.text)
        for name, block in self.blocks.items():
            self.assertEqual(block["limit"], 0, name)

    def test_rebases_are_disabled_for_every_ecosystem(self):
        self.assertEqual(self.text.count("rebase-strategy: disabled"), 3)
        for name, block in self.blocks.items():
            self.assertEqual(block["rebase"], "disabled", name)

    def test_directories_stay_on_the_real_manifests(self):
        self.assertEqual(self.blocks["github-actions"]["directory"], "/")
        self.assertEqual(self.blocks["pip"]["directory"], "/")
        self.assertEqual(
            self.blocks["npm"]["directory"],
            "/services/feedback-worker",
        )

    def test_security_updates_are_called_out_as_still_open(self):
        for name in ("github-actions", "pip", "npm"):
            body = "\n".join(self.blocks[name]["body"])
            self.assertIn("Security updates", body, name)

    def test_actions_group_remains_so_a_later_raise_does_not_split(self):
        body = "\n".join(self.blocks["github-actions"]["body"])
        self.assertIn("github-actions:", body)
        self.assertIn('- "*"', body)


if __name__ == "__main__":
    unittest.main()
