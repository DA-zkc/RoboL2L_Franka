#!/usr/bin/env python3
"""Set the absolute FR3 finger gap via the already connected console Runtime."""
import argparse
import http.client
import json
import math
import sys
import time
import uuid


def opening_cm(text):
    try:
        width = float(text)
    except ValueError:
        width = math.nan
    if not math.isfinite(width) or not 0 <= width <= 8:
        raise argparse.ArgumentTypeError("请输入 0–8 cm 范围内的数字")
    return width


def request(port, route, *, body=None, headers=None, instance=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
    try:
        conn.request("GET" if body is None else "POST", "/api/hardware/" + route,
                     body=None if body is None else json.dumps(body), headers=headers or {})
        response = conn.getresponse()
        runtime = response.getheader("X-Runtime-Id")
        if not runtime or (instance is not None and instance != runtime):
            raise RuntimeError("Runtime 已切换或不是控制台服务")
        value = json.load(response)
        if not 200 <= response.status < 300:
            raise RuntimeError(value.get("message_zh") or value.get("error") or response.reason)
        return value, runtime
    finally:
        conn.close()


def set_width(port, width):
    session, instance = request(port, "session")
    job_id = str(uuid.uuid4())
    print(f"目标 {width:g} cm · {session['backend']} · 作业 {job_id}", flush=True)
    job, _ = request(port, "manual/action", instance=instance,
                     headers={"Content-Type": "application/json", "X-Console-Request": "1",
                              "X-Runtime-Id": instance, "X-Session-Id": session["session_id"] or ""},
                     body={"request_id": job_id, "action": "gripper", "arguments": {"position": width / 8}})
    deadline = time.monotonic() + 300
    while job.get("status") in ("accepted", "running"):
        if time.monotonic() >= deadline:
            raise RuntimeError("等待回执超时")
        time.sleep(0.25)
        snapshot, _ = request(port, "state", instance=instance)
        job = snapshot["jobs"].get(job_id, {})
    if job.get("id") != job_id:
        raise RuntimeError("找不到本次作业的回执")
    result = job.get("result") or {}
    diagnostics = (result.get("execution") or {}).get("diagnostics") or {}
    actual = diagnostics.get("actual_width_mm")
    if isinstance(actual, (float, int)) and math.isfinite(actual):
        print(f"夹爪回执读数 {actual / 10:.2f} cm")
    if job.get("status") != "completed" or result.get("ok") is not True:
        raise RuntimeError(job.get("message_zh") or job.get("error") or result.get("error_zh")
                           or result.get("error") or "未确认完成")
    print("模拟夹爪命令完成（无实机动作）" if result.get("synthetic") else "夹爪命令完成")


def main():
    parser = argparse.ArgumentParser(description="通过已连接的控制台设置两指间距（cm），只发送一次。")
    parser.add_argument("cm", nargs="?", type=opening_cm, help="绝对开度，0–8 cm")
    parser.add_argument("--port", type=int, default=8771, help="本机 Runtime 端口（默认 8771）")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("端口必须为 1–65535")
    try:
        width = args.cm if args.cm is not None else opening_cm(input("目标开度 (0–8 cm): "))
    except (argparse.ArgumentTypeError, EOFError) as exc:
        parser.error(str(exc))
    try:
        set_width(args.port, width)
    except (OSError, http.client.HTTPException, ValueError, KeyError, RuntimeError) as exc:
        print(f"操作未确认成功 · {exc}。请核对控制台连接和作业记录，脚本不会重发。", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
