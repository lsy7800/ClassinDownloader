# src/manifest.py
import json
import os
from datetime import datetime
from pathlib import Path

from config.config import MANIFEST_FILE
from utils.logger import logger

PENDING = "pending"
DONE = "done"
FAILED = "failed"   # 可重试的失败
GONE = "gone"       # 永久失败（404、无回放）


class Manifest:
    """下载任务清单：记录每个视频的状态，是判断"是否全部下载完成"的唯一依据"""

    def __init__(self, path: Path = MANIFEST_FILE):
        self.path = path
        self.tasks: dict[str, dict] = {}
        if self.path.exists():
            try:
                self.tasks = json.loads(self.path.read_text(encoding="utf-8"))
            except json.JSONDecodeError as e:
                logger.error("manifest 文件损坏，将重新创建: {}", e)

    def _save(self) -> None:
        """原子写入，避免程序中断时把清单写坏"""
        self.path.parent.mkdir(exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.tasks, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

    @staticmethod
    def _now() -> str:
        return datetime.now().isoformat(timespec="seconds")

    def upsert_task(self, key: str, **fields) -> dict:
        """新增任务；已存在的任务只更新 url 等信息，保留其状态"""
        task = self.tasks.get(key)
        if task is None:
            task = {"status": PENDING, "attempts": 0, "last_error": None, "size": None}
            self.tasks[key] = task
        task.update(fields)
        task["updated_at"] = self._now()
        self._save()
        return task

    def mark(self, key: str, status: str, **fields) -> None:
        task = self.tasks[key]
        task["status"] = status
        task.update(fields)
        task["updated_at"] = self._now()
        self._save()

    def pending_tasks(self) -> list[tuple[str, dict]]:
        """返回需要下载的任务（pending + failed）"""
        return [(k, t) for k, t in self.tasks.items() if t["status"] in (PENDING, FAILED)]

    def summary(self) -> dict:
        counts = {PENDING: 0, DONE: 0, FAILED: 0, GONE: 0}
        for t in self.tasks.values():
            counts[t["status"]] += 1

        def items(*statuses):
            return [
                {"key": k, "path": t.get("path"), "error": t.get("last_error")}
                for k, t in self.tasks.items() if t["status"] in statuses
            ]

        return {
            "total": len(self.tasks),
            **counts,
            "unfinished_items": items(PENDING, FAILED),
            "gone_items": items(GONE),
        }
