from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from app.application.governance_labels import governance_stage_label


class OperationalArchiveManifestBuilder:
    def build_manifest(
        self,
        *,
        title: str,
        intro: str,
        current_stage: str,
        exported_at: Any,
        headline: str,
        summary_items: list[tuple[str, Any]],
        landing_paths: list[dict[str, Any]],
        operational_highlights: list[dict[str, Any]],
        next_actions: list[dict[str, Any]],
        export_targets: list[dict[str, Any]],
        recommended_commands: list[dict[str, Any]] | None = None,
        extra_artifacts: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        recommended_open_order: list[str] = ["README.md"]
        for item in landing_paths:
            entrypoint = item.get("entrypoint")
            if (
                isinstance(entrypoint, str)
                and entrypoint
                and entrypoint not in recommended_open_order
            ):
                recommended_open_order.append(entrypoint)
            follow_up = item.get("follow_up")
            if isinstance(follow_up, list):
                for value in follow_up:
                    if isinstance(value, str) and value and value not in recommended_open_order:
                        recommended_open_order.append(value)
        return {
            "title": title,
            "intro": intro,
            "current_stage": current_stage,
            "exported_at": exported_at.isoformat()
            if hasattr(exported_at, "isoformat")
            else str(exported_at),
            "headline": headline,
            "summary_items": [{"label": label, "value": value} for label, value in summary_items],
            "recommended_open_order": recommended_open_order,
            "landing_paths": landing_paths,
            "operational_highlights": operational_highlights[:4],
            "next_actions": next_actions[:4],
            "recommended_commands": self._recommended_commands(recommended_commands or []),
            "artifacts": self.build_export_target_artifacts(
                export_targets, extra_artifacts=extra_artifacts
            ),
        }

    def render_archive_readme(self, manifest: dict[str, Any]) -> str:
        lines = [
            f"# {manifest.get('title', 'InsightSQL 归档包')}",
            "",
            str(manifest.get("intro", "") or "这个压缩包用于统一分享、交接和归档。"),
            "",
            "## 当前概览",
            f"- 当前阶段：{governance_stage_label(manifest.get('current_stage'))}",
            f"- 核心说明：{manifest.get('headline', '待记录')}",
        ]
        summary_items = manifest.get("summary_items")
        summary_items = summary_items if isinstance(summary_items, list) else []
        for item in summary_items:
            if isinstance(item, dict):
                lines.append(f"- {item.get('label', '指标')}：{item.get('value', '待记录')}")
        if not summary_items:
            lines.append("- 当前没有额外摘要指标。")
        lines.append("")
        lines.append("## 推荐打开顺序")
        recommended_open_order = manifest.get("recommended_open_order")
        recommended_open_order = (
            recommended_open_order if isinstance(recommended_open_order, list) else []
        )
        for item in recommended_open_order:
            lines.append(f"- {item}")
        if not recommended_open_order:
            lines.append("- README.md")
        lines.append("")
        lines.append("## 分享落点")
        landing_paths = manifest.get("landing_paths")
        landing_paths = landing_paths if isinstance(landing_paths, list) else []
        for item in landing_paths:
            if not isinstance(item, dict):
                continue
            raw_follow_up = item.get("follow_up")
            follow_up = raw_follow_up if isinstance(raw_follow_up, list) else []
            lines.extend(
                [
                    f"### {item.get('label', item.get('key', '分享路径'))}",
                    f"- 先看：{item.get('entrypoint', '待记录')}",
                    f"- 再看：{'、'.join(str(value) for value in follow_up if isinstance(value, str) and value) or '无'}",
                    f"- 说明：{item.get('reason', '')}",
                    "",
                ]
            )
        if not landing_paths:
            lines.extend(["- 当前没有额外分享落点。", ""])

        lines.append("## 推荐命令")
        recommended_commands = manifest.get("recommended_commands")
        recommended_commands = (
            recommended_commands if isinstance(recommended_commands, list) else []
        )
        if recommended_commands:
            for item in recommended_commands:
                if not isinstance(item, dict):
                    continue
                label = str(item.get("label") or "推荐命令").strip() or "推荐命令"
                command = str(item.get("command") or "").strip()
                reason = str(item.get("reason") or "").strip()
                lines.append(f"- {label}：`{command}`")
                if reason:
                    lines.append(f"  - {reason}")
        else:
            lines.append("- 当前没有推荐命令。")
        lines.append("")

        lines.append("## 文件清单")
        artifacts = manifest.get("artifacts")
        artifacts = artifacts if isinstance(artifacts, list) else []
        for item in artifacts:
            if not isinstance(item, dict):
                continue
            lines.append(
                f"- {item.get('label', item.get('key', '文件'))}：{item.get('filename', '')}；{item.get('description', '')}"
            )
        if not artifacts:
            lines.append("- 当前没有额外文件清单。")
        lines.append("")
        return "\n".join(lines)

    def build_export_target_artifacts(
        self,
        export_targets: list[dict[str, Any]],
        *,
        extra_artifacts: list[dict[str, Any]] | None = None,
    ) -> list[dict[str, Any]]:
        artifacts = [
            {
                "key": str(item.get("key", "artifact")),
                "label": str(item.get("label", item.get("key", "导出项"))),
                "filename": str(item.get("filename", "")),
                "path": str(item.get("path", "")),
                "description": str(item.get("description", "")),
                "recommended_for": str(item.get("recommended_for", "")),
                "available_in_archive_only": False,
            }
            for item in export_targets
        ]
        artifacts.extend(extra_artifacts or [])
        return artifacts

    def _recommended_commands(
        self, recommended_commands: list[dict[str, Any]]
    ) -> list[dict[str, str]]:
        return [
            {
                "label": str(item.get("label") or "推荐命令"),
                "command": str(item.get("command") or ""),
                "reason": str(item.get("reason") or ""),
            }
            for item in recommended_commands
        ]

    def find_export_target(
        self, export_targets: Iterable[dict[str, Any]], key: str
    ) -> dict[str, Any]:
        for item in export_targets:
            if item.get("key") == key:
                return item
        return {}
