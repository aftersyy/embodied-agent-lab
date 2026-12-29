"""Service-level retries only before any output. No second chance for task failure."""

import json
import random
import time

from kimi_trial.isolation import Failure


def metered(send):
    def request(body):
        for i in range(4):
            buffered = []
            emitted = False
            rate = False
            for line in send(body):
                if not emitted:
                    buffered.append(line)
                    if not line.startswith("data:") or line[5:].strip() in (
                        "",
                        "[DONE]",
                    ):
                        continue
                    event = json.loads(line[5:])
                    tag = event.get("type", "")
                    if tag in ("error", "response.failed", "response.incomplete"):
                        raw = str(event).lower()
                        if "balance" in raw or "insufficient_quota" in raw:
                            raise Failure("接口额度不可用")
                        rate = any(
                            word in raw
                            for word in (
                                "rate_limit",
                                "overloaded",
                                "tpm",
                                "rpm",
                                "server_error",
                                "too many",
                                "429",
                                "too_many",
                                "busy",
                            )
                        )
                        if not rate:
                            raise Failure("服务未完成当前请求")
                        break
                    if tag in ("response.created", "response.in_progress", "ping"):
                        continue
                    emitted = True
                    yield from buffered
                    buffered.clear()
                else:
                    yield line
            if emitted:
                return
            if i == 3:
                raise Failure("限流后无输出" if rate else "连接中断且无输出")
            print("BACKOFF", i + 1, "rate" if rate else "empty", flush=True)
            time.sleep(10 * 2**i + random.uniform(1, 5))

    return request
