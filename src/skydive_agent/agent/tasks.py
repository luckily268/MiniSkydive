"""Windows checkpoints. A queue is live only in the session that created it."""
from collections import deque
import asyncio
import json
import re
import sqlite3
import time
from uuid import uuid4

from ..context.layers import _PRIVATE

WEEK = 7 * 86400
# The service can have several connected desktop clients. Never offer a live job.
_live = set()


def clean(value):
    if isinstance(value, str):
        return "[敏感内容已省略]" if _PRIVATE.search(value) else value
    if isinstance(value, list):
        return [clean(v) for v in value]
    if isinstance(value, dict):
        return {k: v if k in ("sha256", "来源", "url_digest") and isinstance(v, str)
                and re.fullmatch("[a-f0-9]{64}", v) else clean(v) for k, v in value.items()}
    return value


def resume_number(text):
    text = text.replace("继续执行", "继续").replace("恢复执行", "恢复")
    match = re.fullmatch(r"(?:请)?(?:继续|恢复)(?:刚才|上次|之前|昨天)?的?(?:未完成的?)?(?:任务)?(?:第?([一二三四五六七八九\d]+)(?:个任务|号)?)?", text.strip(" 。！"))
    if not match:
        return None
    raw = match[1] or "0"
    return int(raw.translate(str.maketrans("一二三四五六七八九", "123456789"))) if len(raw) <= 4 else -1


class TaskShelf:
    def __init__(self, path):
        self.db = sqlite3.connect(path or ":memory:", timeout=.3)
        self.db.execute("PRAGMA secure_delete=ON")
        self.db.execute("CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, stamp REAL, payload TEXT)")
        self.queue = deque()
        self.current = None
        self.prune()

    def prune(self):
        with self.db:
            self.db.execute("DELETE FROM jobs WHERE stamp <= ?", (time.time() - WEEK,))

    def put(self, job):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO jobs VALUES(?,?,?)",
                            (job["id"], time.time(), json.dumps({k: v if k in ("id", "handled", "pending_key") else clean(v)
                                         for k, v in job.items()}, ensure_ascii=False)))

    def make(self, goal, mode, queued=False):
        job = dict(id=uuid4().hex, goal=goal, mode=mode, created=time.time(), reason="等待执行" if queued else "运行中断",
                   actions=[], inflight="", steps=[], updates=[], facts=[], results=[], completed=0, calls=0)
        self.put(job)
        if queued:
            self.queue.append(job)
        else:
            self.current = job
        _live.add(job["id"])
        return job

    def available(self):
        self.prune()
        jobs = []
        for ident, raw in self.db.execute("SELECT id,payload FROM jobs ORDER BY stamp DESC"):
            if ident not in _live:
                try:
                    jobs.append(json.loads(raw))
                except ValueError:
                    continue
        return jobs

    def remove(self, ident):
        with self.db:
            self.db.execute("DELETE FROM jobs WHERE id=?", (ident,))
        self.queue = deque(j for j in self.queue if j["id"] != ident)
        _live.discard(ident)

    def claim(self, job):
        self.current = job
        _live.add(job["id"])
        job["reason"] = "运行中断"
        self.put(job)

    def snapshot(self, plan, policy):
        job = self.current
        if not job:
            return
        if plan and not plan.direct:
            job.update(steps=plan.steps, completed=plan.completed, facts=plan.facts,
                       results=plan.results[-6:], checks=plan.checks, evidence=plan.evidence,
                       updates=plan.updates, calls=plan.calls,
                       status=plan.status, handled=list(plan.handled)[-256:])
        if policy:
            job.update(mode=policy.key, executed=policy.steps)
        self.put(job)

    def before(self, description, key=""):
        if self.current:
            self.current["pending_key"] = key
            self.current["inflight"] = description
            self.put(self.current)

    def after(self, description):
        if self.current:
            job = self.current
            job["actions"] = (job["actions"] + [description])[-32:]
            job["inflight"] = ""
            job.pop("pending_key", None)
            self.put(job)

    def finish(self, discard, reason):
        if self.current:
            job = self.current
            if discard:
                self.remove(job["id"])
            else:
                job["reason"] = reason or "任务中断"
                self.put(job)
                _live.discard(job["id"])
            self.current = None

    def detach_queue(self):
        while self.queue:
            _live.discard(self.queue.popleft()["id"])

    def close(self):
        if self.current:
            _live.discard(self.current["id"])
        self.detach_queue()
        self.db.close()


def review(job):
    """Read-only projection of a checkpoint. Never execute saved actions."""
    from .delivery import requirements, verify
    lines = list(job.get("actions", [])[-12:])
    checks = job.get("checks", {})
    for report in checks.values():
        lines.extend(report.get("问题", [])[:3])
    issue = verify(requirements(job["goal"], job.get("updates", [])), checks, job.get("evidence", []))
    if issue:
        lines.append(issue)
    return lines


class TaskControl:
    """Foreground ownership and queue transitions on the session event loop."""

    async def publish_tasks(self, note=""):
        shelf = self.runtime.shelf
        if not shelf or not self._skills_allowed():
            return
        def item(job):
            return {k: job[k] for k in ("id", "goal", "reason", "inflight", "completed")} | {
                "review": review(job),
                "total": len(job["steps"]), "last": job.get("status", ""),
                "update": job["updates"][-1] if job["updates"] else ""}
        self.saved_tasks = shelf.available()
        await self.emit("task.shelf", saved=[item(j) for j in self.saved_tasks],
                        queue=[item(j) for j in shelf.queue], note=note)

    async def task_command(self, text):
        shelf = self.runtime.shelf
        if not shelf or not self._skills_allowed():
            return False
        command = text.strip(" 。！")
        if command in ("暂停并保存", "保存进度", "保存并暂停") and shelf.current:
            await self.runtime.stop_current(reason="checkpoint")
            return True
        if command.startswith(("排队", "加入队列", "插队")):
            self.runtime.set_soft_pause(False)
            goal = re.sub(r"^(排队|加入队列|插队)[，,:： ]*", "", command)
            if not goal:
                await self.publish_tasks("请说明要加入队列的任务")
                return True
            if self.runtime.is_idle:
                await self._start_task(goal, source="text")
            else:
                await self.enqueue(goal, command.startswith("插队"))
            return True
        checked = command.startswith("已核对")
        n = resume_number(command.removeprefix("已核对").lstrip("，, "))
        if n is None or not self.runtime.is_idle:
            return False
        if n == 0 and len(self.saved_tasks) == 1:
            n = 1
        if not 1 <= n <= len(self.saved_tasks):
            await self.publish_tasks("请在任务面板选择，或说「恢复任务一」" if self.saved_tasks else "没有可恢复的任务")
        else:
            await self.resume_job(self.saved_tasks[n-1]["id"], checked)
        return True

    async def enqueue(self, goal, priority=False):
        shelf = self.runtime.shelf
        if len(shelf.queue) >= 32:
            await self.publish_tasks("队列已满，请先完成或移除任务")
            return
        job = shelf.make(goal, self.reasoning_mode, queued=True)
        if priority:
            shelf.queue.rotate(1)
            job["priority"] = True
        await self.publish_tasks("已加入队列 · " + goal[:30])

    async def resume_job(self, ident, checked=False):
        shelf = self.runtime.shelf
        if not self.runtime.is_idle or self._active_task_id:
            await self.publish_tasks("请等当前任务结束再恢复")
            return
        job = next((j for j in shelf.available() if j["id"] == ident), None)
        if not job:
            await self.publish_tasks("该任务已过期或正在运行")
            return
        if job["inflight"] and not checked:
            index = next((i for i, row in enumerate(self.saved_tasks, 1) if row["id"] == ident), 1)
            await self.publish_tasks(f"上次操作结果未知，请先核对，再点确认或说「已核对，恢复任务{index}」")
            return
        if "[敏感内容已省略]" in job["goal"] or any("[敏感内容已省略]" in s for s in job["updates"]):
            await self.publish_tasks("原要求含敏感信息，未完整保存，请重新提交")
            return
        if job["inflight"]:
            if job.get("pending_key"):
                job.setdefault("handled", []).append(job.pop("pending_key"))
            job["actions"].append("用户已核对，禁止重复上次操作：" + job["inflight"])
            job["inflight"] = ""
        await self._start_task(job["goal"], source="text", restored=job)

    async def terminal(self, status, reason):
        shelf = self.runtime.shelf
        if not shelf or not self._active_task_id:
            return
        done = status == "completed"
        cancelled = status == "cancelled" and (
            reason in ("user_stop", "user_esc", "task.dismiss") or reason.startswith("nack:"))
        reason = {"shutdown": "程序退出或连接中断", "checkpoint": "已手动保存",
                  "live_stop": "语音会话结束", "drive_consent_revoked": "桌面控制已关闭",
                  "superseded_by_new_input": "收到新任务"}.get(reason, reason)
        shelf.finish(done or cancelled, reason)
        if not done:
            shelf.detach_queue()
        elif shelf.queue:
            worker = self.runtime._active_task
            if worker:
                worker.add_done_callback(self.schedule_next)
        await self.publish_tasks()

    def schedule_next(self, worker):
        if not self.ending and self.runtime._active_task is worker:
            self.pump = asyncio.create_task(self.run_next())

    async def run_next(self):
        shelf = self.runtime.shelf
        if (self.ending or not shelf or not self._skills_allowed() or not self.runtime.is_idle
                or self._active_task_id or not shelf.queue):
            return
        job = shelf.queue.popleft()
        if time.time() - job["created"] >= WEEK:
            shelf.remove(job["id"])
            await self.publish_tasks("已清理过期任务")
            return await self.run_next()
        try:
            await self._start_task(job["goal"], source="text", queued=job)
        finally:
            if shelf.current is not job and job not in shelf.queue:
                _live.discard(job["id"])
