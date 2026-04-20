"""MCP adapter: spawn stdio MCP servers and expose their tools as CrewAI tools.

This gives ScrapFather an "MCP layer" on top of its native Python tools.
At startup we attempt to spawn the configured MCP servers (Fetch, DuckDuckGo).
For each tool the server advertises via `list_tools()` we dynamically build a
CrewAI `BaseTool` subclass whose `_run` synchronously drives the MCP session.

Design notes (fixed after early bugs):

1. **Background event loop thread.** CrewAI calls `_run` synchronously from
   many worker threads, and the MCP SDK is async. We run a dedicated asyncio
   loop on a background thread and submit coroutines to it with
   `run_coroutine_threadsafe`.

2. **Long-lived runner task per session.** The MCP stdio client and
   `ClientSession` async context managers use anyio cancel scopes that MUST
   be entered and exited in the same task. An `AsyncExitStack` across
   separate entry/exit calls crashes with "Attempted to exit cancel scope in
   a different task". Instead, each session runs one long-lived coroutine
   that owns the context managers and processes a request queue.

3. **Dynamic CrewAI tool classes.** We build one `BaseTool` subclass per MCP
   tool at startup. Class-body names that shadow enclosing-scope variables
   (e.g. `description`) are aliased with a leading underscore to avoid the
   Python class-body scope gotcha.
"""

from __future__ import annotations

import asyncio
import logging
import shlex
import threading
import traceback
from concurrent.futures import Future
from typing import Any, Type

from crewai.tools import BaseTool
from pydantic import BaseModel, Field, create_model

from scrapfather.config import get_settings
from scrapfather.tools._common import safe_tool, truncate

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# background event loop thread
# ---------------------------------------------------------------------------


class _LoopThread:
    def __init__(self) -> None:
        self.loop = asyncio.new_event_loop()
        self._t = threading.Thread(target=self._run, daemon=True, name="mcp-loop")

    def _run(self) -> None:
        asyncio.set_event_loop(self.loop)
        self.loop.run_forever()

    def start(self) -> None:
        self._t.start()

    def submit(self, coro: Any) -> Future[Any]:
        return asyncio.run_coroutine_threadsafe(coro, self.loop)

    def stop(self) -> None:
        self.loop.call_soon_threadsafe(self.loop.stop)


# ---------------------------------------------------------------------------
# MCP session: one long-lived task owning the stdio + ClientSession contexts
# ---------------------------------------------------------------------------


class _McpSession:
    def __init__(self, name: str, command: str, loop_thread: _LoopThread) -> None:
        self.name = name
        self.command = command
        self._loop_thread = loop_thread
        self._request_q: asyncio.Queue | None = None
        self._ready: asyncio.Event | None = None
        self._tools_list: list[Any] = []
        self._runner_task: asyncio.Task | None = None
        self._startup_error: BaseException | None = None

    # -- runner coroutine (owns all async contexts) -------------------------

    async def _run_forever(self) -> None:
        try:
            from mcp import ClientSession, StdioServerParameters
            from mcp.client.stdio import stdio_client
        except Exception as exc:  # noqa: BLE001
            self._startup_error = exc
            assert self._ready is not None
            self._ready.set()
            return

        parts = shlex.split(self.command)
        if not parts:
            self._startup_error = RuntimeError("empty MCP command")
            assert self._ready is not None
            self._ready.set()
            return
        params = StdioServerParameters(command=parts[0], args=parts[1:])

        try:
            async with stdio_client(params) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    tools_resp = await session.list_tools()
                    self._tools_list = list(tools_resp.tools)
                    assert self._ready is not None
                    self._ready.set()

                    assert self._request_q is not None
                    while True:
                        item = await self._request_q.get()
                        if item is None:  # shutdown sentinel
                            return
                        tool_name, args, fut = item
                        try:
                            result = await session.call_tool(tool_name, args)
                            parts_out: list[str] = []
                            for c in getattr(result, "content", []) or []:
                                text = getattr(c, "text", None)
                                if text:
                                    parts_out.append(text)
                                else:
                                    parts_out.append(str(c))
                            out = "\n".join(parts_out) if parts_out else "(empty)"
                            if not fut.done():
                                fut.set_result(out)
                        except Exception as exc:  # noqa: BLE001
                            if not fut.done():
                                fut.set_exception(exc)
        except BaseException as exc:  # noqa: BLE001
            if self._ready is not None and not self._ready.is_set():
                self._startup_error = exc
                self._ready.set()
            else:
                log.warning("MCP session %r terminated: %s", self.name, exc)

    # -- public sync API (called from CrewAI worker threads) ---------------

    async def _start_async(self) -> list[Any]:
        self._request_q = asyncio.Queue()
        self._ready = asyncio.Event()
        self._runner_task = asyncio.create_task(self._run_forever())
        await self._ready.wait()
        if self._startup_error is not None:
            # Propagate the real cause so the caller can log it.
            raise self._startup_error
        return self._tools_list

    def connect_sync(self, timeout: float = 30.0) -> list[Any]:
        fut = self._loop_thread.submit(self._start_async())
        return fut.result(timeout=timeout)

    async def _call_async(self, tool_name: str, arguments: dict[str, Any]) -> str:
        assert self._request_q is not None
        fut: asyncio.Future[str] = asyncio.get_running_loop().create_future()
        await self._request_q.put((tool_name, arguments, fut))
        return await fut

    def call_sync(self, tool_name: str, arguments: dict[str, Any]) -> str:
        fut = self._loop_thread.submit(self._call_async(tool_name, arguments))
        return fut.result(timeout=120)

    async def _stop_async(self) -> None:
        if self._request_q is not None:
            await self._request_q.put(None)
        if self._runner_task is not None:
            try:
                await asyncio.wait_for(self._runner_task, timeout=5.0)
            except Exception:  # noqa: BLE001
                self._runner_task.cancel()

    def close_sync(self) -> None:
        try:
            self._loop_thread.submit(self._stop_async()).result(timeout=10)
        except Exception:  # noqa: BLE001
            pass


# ---------------------------------------------------------------------------
# dynamic CrewAI tool generation
# ---------------------------------------------------------------------------


_PY_TYPES: dict[str, type] = {
    "string": str,
    "integer": int,
    "number": float,
    "boolean": bool,
    "array": list,
    "object": dict,
}


def _schema_to_pydantic(name: str, json_schema: dict[str, Any] | None) -> Type[BaseModel]:
    if not json_schema or json_schema.get("type") != "object":
        return create_model(f"{name}Input", __base__=BaseModel)
    props = json_schema.get("properties", {}) or {}
    required = set(json_schema.get("required", []) or [])
    fields: dict[str, Any] = {}
    for pname, pschema in props.items():
        py_type = _PY_TYPES.get((pschema or {}).get("type", "string"), str)
        desc = ((pschema or {}).get("description") or "")[:200]
        if pname in required:
            fields[pname] = (py_type, Field(..., description=desc))
        else:
            fields[pname] = (py_type | None, Field(default=None, description=desc))
    return create_model(f"{name}Input", __base__=BaseModel, **fields)  # type: ignore[call-overload]


def _make_tool(session: _McpSession, mcp_tool: Any, prefix: str) -> BaseTool:
    # IMPORTANT: the class body below cannot reference these with the same
    # names as the fields being declared (e.g. `description: str = description`)
    # because the class-body scope shadows the closure lookup. Use aliases.
    _tool_name = f"mcp_{prefix}_{mcp_tool.name}"
    _raw_desc = (getattr(mcp_tool, "description", None) or f"MCP tool {mcp_tool.name}").strip()
    _desc = f"[MCP:{prefix}] " + truncate(_raw_desc, 300)
    _args_schema_cls = _schema_to_pydantic(_tool_name, getattr(mcp_tool, "inputSchema", None))
    _session = session
    _mcp_tool_name = mcp_tool.name

    class _Dynamic(BaseTool):
        name: str = _tool_name
        description: str = _desc
        args_schema: Type[BaseModel] = _args_schema_cls  # type: ignore[assignment]

        @safe_tool
        def _run(self, **kwargs: Any) -> str:
            clean = {k: v for k, v in kwargs.items() if v is not None}
            return truncate(_session.call_sync(_mcp_tool_name, clean), 8000)

    _Dynamic.__name__ = f"Mcp_{prefix}_{mcp_tool.name}"
    return _Dynamic()


# ---------------------------------------------------------------------------
# public registry
# ---------------------------------------------------------------------------


class McpRegistry:
    def __init__(self) -> None:
        self._loop_thread: _LoopThread | None = None
        self._sessions: list[_McpSession] = []
        self._tools: list[BaseTool] = []
        self._started: bool = False

    def start(self) -> None:
        if self._started:
            return
        self._started = True
        s = get_settings()
        self._loop_thread = _LoopThread()
        self._loop_thread.start()

        for prefix, cmd in (
            ("fetch", s.mcp_fetch_cmd),
            ("ddg", s.mcp_duckduckgo_cmd),
        ):
            if not cmd:
                continue
            session = _McpSession(prefix, cmd, self._loop_thread)
            try:
                mcp_tools = session.connect_sync()
            except BaseException as exc:  # noqa: BLE001
                msg = str(exc) or repr(exc)
                log.warning(
                    "MCP server %r (%s) failed to start: %s: %s",
                    prefix,
                    cmd,
                    type(exc).__name__,
                    msg,
                )
                log.warning("MCP startup traceback:\n%s", traceback.format_exc())
                # keep session reference so we can try to stop its runner cleanly
                self._sessions.append(session)
                continue

            self._sessions.append(session)
            for mt in mcp_tools:
                try:
                    self._tools.append(_make_tool(session, mt, prefix))
                except Exception as exc:  # noqa: BLE001
                    log.warning(
                        "Skipping MCP tool %s: %s: %s",
                        getattr(mt, "name", "?"),
                        type(exc).__name__,
                        exc,
                    )
            log.info("MCP server %r up with %d tools", prefix, len(mcp_tools))

    def stop(self) -> None:
        for s in self._sessions:
            s.close_sync()
        self._sessions.clear()
        if self._loop_thread is not None:
            self._loop_thread.stop()
            self._loop_thread = None
        self._tools.clear()
        self._started = False

    def tools(self) -> list[BaseTool]:
        return list(self._tools)


_registry: McpRegistry | None = None


def get_mcp_registry() -> McpRegistry:
    global _registry
    if _registry is None:
        _registry = McpRegistry()
    return _registry
