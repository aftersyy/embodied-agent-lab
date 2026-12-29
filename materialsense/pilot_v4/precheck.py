"""No provider calls. Replay outbound schemas against an offline, rejecting endpoint."""

from tempfile import TemporaryDirectory

from kimi_trial.isolation import Failure

from .worker import Episode, Path, Remote, proto, relay


class Dry:
    def __init__(self, t):
        self.t = t

    def list(self):
        return [
            {
                "name": s["name"],
                "description": s["description"],
                "input_schema": s["inputSchema"],
            }
            for s in proto.tools(self.t.env.public)
        ]


def test(j):
    with TemporaryDirectory() as tmp:
        t = Episode(Path(tmp), j, "kimi")

        accepted = []

        def stub(body):
            accepted.append(body["model"])
            return []

        with relay(t, stub) as a:
            c = Remote(t, tmp, *a)
            try:
                c.start(Dry(t))
                c.play()
            except (Failure, RuntimeError):
                assert accepted == [t.engine[0]] and t.issue == "模型响应未完整结束", (
                    t.issue
                )
                print(j["task"], j["mode"], "local-only check passed")
            else:
                raise RuntimeError("Empty stub unexpectedly accepted")
            finally:
                c.close()


if __name__ == "__main__":
    for task in ("match", "assembly"):
        for mode in ("A", "B"):
            test(
                next(j for j in proto.jobs() if j["task"] == task and j["mode"] == mode)
            )
