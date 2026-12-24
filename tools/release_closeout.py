"""Read-only final release closeout checks."""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path, PurePosixPath
from typing import Any

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import release_identity, release_state


class CloseoutError(ValueError):
    """A required final closeout fact is missing or inconsistent."""


def _json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise CloseoutError("cannot read %s: %s" % (path, exc)) from exc
    if not isinstance(value, dict):
        raise CloseoutError("%s is not a JSON object" % path)
    return value


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _required_file(root: Path, path: Path, label: str) -> Path:
    path = path if path.is_absolute() else root / path
    if not path.is_file():
        raise CloseoutError("missing %s: %s" % (label, path))
    return path


ARCHIVE_REQUIRED_FILES = (
    "quality-v{version}.json",
    "quality-v{version}.manifest.json",
    "quality-v{version}-complete.json",
    "quality-v{version}-complete.manifest.json",
    "post_release.json",
    "publish.log",
    "online-manifest.json",
)
READBACK_REQUIRED_CHECKS = (
    "ota_manifest",
    "zip",
    "dmg",
    "public_source",
    "checksums",
    "public_ci",
    "final_startup",
)


def _safe_archive_index_path(root: Path) -> Path:
    relative = PurePosixPath("outputs/release-candidates/archive-index.json")
    path = root / relative
    current = root
    for part in relative.parts:
        current /= part
        if current.is_symlink():
            raise CloseoutError("unsafe archive index path: %s" % relative)
    if not path.is_file():
        raise CloseoutError("missing archive index: %s" % path)
    return path


def _archive_relative_path(root: Path, relative: str) -> Path:
    candidate = PurePosixPath(relative)
    if (candidate.is_absolute() or candidate.as_posix() != relative
            or ".." in candidate.parts or "." in candidate.parts):
        raise CloseoutError("unsafe archived evidence path: %s" % relative)
    path = root / relative
    current = root
    for part in candidate.parts:
        current /= part
        if current.is_symlink():
            raise CloseoutError("unsafe archived evidence path: %s" % relative)
    try:
        resolved = path.resolve(strict=True)
        resolved.relative_to(root.resolve())
    except (OSError, ValueError) as exc:
        raise CloseoutError("unsafe archived evidence path: %s" % relative) from exc
    if path.is_symlink() or not path.is_file():
        raise CloseoutError("unsafe archived evidence path: %s" % relative)
    return path


def _archive(root: Path, version: str, label: str | None = None) -> dict[str, Any]:
    index_path = _safe_archive_index_path(root)
    index = _json(index_path)
    try:
        folder_name = release_identity.archive_folder_name(version, label)
    except ValueError as exc:
        raise CloseoutError(str(exc)) from exc
    folder = "outputs/release-candidates/%s/" % folder_name
    entries = [entry for entry in index.get("files", [])
               if isinstance(entry, dict) and isinstance(entry.get("to"), str)
               and entry["to"].startswith(folder)]
    if not entries:
        raise CloseoutError("archive index has no entries for %s" % folder_name)
    actual_paths = [entry["to"] for entry in entries]
    if len(actual_paths) != len(set(actual_paths)):
        raise CloseoutError("duplicate archive evidence entries for %s" % folder_name)
    expected = {folder + template.format(version=version) for template in ARCHIVE_REQUIRED_FILES}
    receipt_path = folder + "post_release.json"
    receipt = _json(_archive_relative_path(root, receipt_path))
    if receipt.get("version") != version:
        raise CloseoutError("post_release.json is for version %r, not %s"
                            % (receipt.get("version"), version))
    followup = (receipt.get("followup_log") or {}).get("path")
    if followup:
        candidate = PurePosixPath(followup)
        if (candidate.is_absolute() or candidate.as_posix() != followup or len(candidate.parts) != 1
                or followup in ARCHIVE_REQUIRED_FILES):
            raise CloseoutError("unsafe followup log path in post_release.json")
        declared_sha = (receipt.get("followup_log") or {}).get("sha256")
        if not isinstance(declared_sha, str) or len(declared_sha) != 64:
            raise CloseoutError("post_release.json carries no valid followup_log.sha256")
        followup_relative = folder + followup
        followup_file = _archive_relative_path(root, followup_relative)
        if _sha256(followup_file) != declared_sha:
            raise CloseoutError("followup log hash mismatch")
        expected.add(followup_relative)
    actual = set(actual_paths)
    if actual != expected:
        raise CloseoutError("missing required archive evidence for %s" % folder_name)
    for entry in entries:
        path = _archive_relative_path(root, entry["to"])
        actual_hash = _sha256(path)
        if actual_hash != entry.get("sha256"):
            raise CloseoutError("hash mismatch: %s" % entry["to"])
    complete_quality = _json(_archive_relative_path(root, folder + "quality-v%s-complete.json" % version))
    if (complete_quality.get("status") != "release_candidate"
            or (complete_quality.get("release_qualification") or {}).get("stage") != "complete"):
        raise CloseoutError("complete quality record is not a complete frozen qualification")
    if receipt.get("status") not in {None, "incomplete", "complete"}:
        raise CloseoutError("post_release.json has invalid status")
    retrospective = receipt.get("evidence_kind") == "retrospective_readback_not_execution_receipt"
    if receipt.get("status") == "complete" and retrospective:
        raise CloseoutError("post_release.json cannot be complete retrospective evidence")
    if receipt.get("status") == "incomplete" and not retrospective:
        raise CloseoutError("incomplete post_release.json lacks retrospective boundary")
    if retrospective:
        scenarios = receipt.get("scenarios")
        pending = receipt.get("pending_scenarios")
        if not isinstance(scenarios, list) or not scenarios:
            raise CloseoutError("retrospective post_release.json lacks scenario matrix")
        if not isinstance(pending, list) or pending:
            raise CloseoutError("retrospective post_release.json still has pending scenarios")
        for item in scenarios:
            if (not isinstance(item, dict)
                    or (item.get("required") is True and item.get("status") != "passed")):
                raise CloseoutError("retrospective post_release.json has unpassed required scenario")
    if receipt.get("archive_label") != label:
        raise CloseoutError("archive label %r does not match %r" % (receipt.get("archive_label"), label))
    return {"index": str(index_path), "files": sorted(actual)}

def _bound_reference(reference: Any, path: Path, label: str) -> None:
    if not isinstance(reference, dict) or reference.get("content_sha256") != _sha256(path):
        raise CloseoutError("%s is not bound to the complete release state" % label)


def _complete_state_binding(state: dict[str, Any], quality: Path, readback: Path, click: Path) -> None:
    if (state.get("schema_version") != 1
            or not all(isinstance(state.get(key), str) and state[key] for key in
                       ("anchor_id", "anchor_path", "anchor_digest"))):
        raise CloseoutError("frozen release identity is not valid")
    candidate = state.get("candidate_identity")
    artifacts = state.get("artifacts")
    if (not isinstance(candidate, dict) or not isinstance(candidate.get("candidate_digest"), str)
            or not candidate["candidate_digest"] or not isinstance(candidate.get("artifacts"), dict)
            or not isinstance(artifacts, dict)
            or set(candidate["artifacts"]) != {"app", "dmg", "zip", "ota_manifest"}
            or set(artifacts) != {"app", "dmg", "zip", "ota_manifest"}):
        raise CloseoutError("frozen candidate identity is not valid")
    observations = state.get("observations")
    if not isinstance(observations, dict):
        raise CloseoutError("complete release state lacks acceptance observations")
    _bound_reference(observations.get("acceptance_quality"), quality, "complete quality")
    _bound_reference(observations.get("readback"), readback, "frozen readback")
    _bound_reference(observations.get("click_walkthrough"), click, "click walkthrough")


def _git_remote_tip(root: Path, branch: str, remote: str) -> str:
    result = subprocess.run(["git", "ls-remote", remote, "refs/heads/" + branch],
                            cwd=str(root), capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise CloseoutError("remote tip lookup failed: %s" % result.stderr.strip())
    line = next((line for line in result.stdout.splitlines() if line.strip()), "")
    if not line:
        raise CloseoutError("remote branch is missing: %s/%s" % (remote, branch))
    return line.split()[0]


def _require_default_click_actions(click_data: dict[str, Any], version: str) -> None:
    """Require the walkthrough contract introduced for releases after v1.4.128."""
    from tools.post_release_click_walkthrough import ACTION_NAMES
    results = click_data.get("results", [])
    if not isinstance(results, list) or any(
            not isinstance(item, dict) or item.get("status") != "pass" for item in results):
        raise CloseoutError("click walkthrough is not fully passed")
    if tuple(int(part) for part in version.split(".")) <= (1, 4, 128):
        return
    passed = {item.get("name") for item in results}
    missing = [name for name in ACTION_NAMES if name not in passed]
    if missing:
        raise CloseoutError("click walkthrough is missing required actions: %s" % ", ".join(missing))


def check(root: Path, version: str, *, state: Path | None = None, quality: Path | None = None,
          readback: Path | None = None, click: Path | None = None, branch: str | None = None,
          remote: str = "origin", label: str | None = None) -> dict[str, Any]:
    root = root.resolve()
    state_path = _required_file(root, state or root / "build/release-state.json", "release state")
    state_data = _json(state_path)
    if state_data.get("version") != version or state_data.get("stage") != "complete":
        raise CloseoutError("release state is not complete for v%s" % version)
    quality_path = _required_file(root, quality or root / ("quality-v%s-complete.json" % version), "complete quality record")
    quality_data = _json(quality_path)
    limitations = quality_data.get("unverified_limitations")
    if ((quality_data.get("release_qualification") or {}).get("stage") != "complete"
            or (limitations is not None and (
                not isinstance(limitations, list)
                or any("不能进入 complete" in str(item) for item in limitations)))):
        raise CloseoutError("quality record is not complete for v%s" % version)
    readback_path = _required_file(root, readback or root / "build/release-frozen-readback.json", "frozen readback")
    readback_data = _json(readback_path)
    if readback_data.get("verified") is not True or readback_data.get("validation_mode") != "frozen_published":
        raise CloseoutError("frozen readback is not verified")
    checks = readback_data.get("checks", {})
    if (not isinstance(checks, dict)
            or set(checks) != set(READBACK_REQUIRED_CHECKS)
            or any(not isinstance(checks.get(name), dict) or checks[name].get("status") != "passed"
                   for name in READBACK_REQUIRED_CHECKS)):
        raise CloseoutError("frozen readback is missing required checks or has failed checks")
    click_path = _required_file(root, click or root / "build/click-final/result.json", "click walkthrough")
    click_data = _json(click_path)
    _require_default_click_actions(click_data, version)
    try:
        release_state.validate_historical(state_path, "complete")
    except (OSError, ValueError, TypeError) as exc:
        raise CloseoutError("frozen release identity is not valid: %s" % exc) from exc
    _complete_state_binding(state_data, quality_path, readback_path, click_path)
    result = {"version": version, "release_state": "complete", "quality": "complete",
              "frozen_readback": "verified", "click_walkthrough": "passed",
              "archive": _archive(root, version, label)}
    if branch:
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(root), capture_output=True,
                              text=True, check=True).stdout.strip()
        tip = _git_remote_tip(root, branch, remote)
        if head != tip:
            raise CloseoutError("remote tip %s does not match HEAD %s" % (tip[:12], head[:12]))
        result["remote_tip"] = tip
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("check")
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--version", required=True)
    parser.add_argument("--state", type=Path)
    parser.add_argument("--quality", type=Path)
    parser.add_argument("--readback", type=Path)
    parser.add_argument("--click", type=Path)
    parser.add_argument("--branch")
    parser.add_argument("--remote", default="origin")
    parser.add_argument("--label")
    args = parser.parse_args(argv)
    try:
        result = check(args.root, args.version, state=args.state, quality=args.quality,
                       readback=args.readback, click=args.click, branch=args.branch, remote=args.remote,
                       label=args.label)
    except CloseoutError as exc:
        print("refused: %s" % exc)
        return 1
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
