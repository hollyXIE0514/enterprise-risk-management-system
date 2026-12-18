"""Login presets for the loopback simulation services only."""
from .archive import HOME


def same_origin(headers, port):
    host = f"127.0.0.1:{port}"
    return (headers.get("host") == host
            and headers.get("origin") == "http://" + host
            and headers.get("x-workbench") == "login")


def preset_password():
    return (HOME / "local-access.txt").read_text(encoding="utf8")


def ledger_handler(native, target):
    from contextlib import closing
    from server import auth
    from .accounting_ai import explain

    class LocalLedger(native.Handler):
        db_path = target
        assistant_writer = staticmethod(explain)

        def do_POST(self):
            if self.path != "/api/workbench/login":
                return super().do_POST()
            if not same_origin(self.headers, self.server.server_port):
                return self._error("请从本机账簿页面登录", 403)
            try:
                payload = self._body()
            except ValueError:
                return self._error("登录请求无效", 400)
            name = payload.get("username") if isinstance(payload, dict) else None
            if name not in ("accountant", "reviewer", "auditor"):
                return self._error("请选择本机仿真角色", 403)
            with closing(self._conn()) as conn:
                user = auth.authenticate(conn, name, preset_password())
                if not user or user["role"] != name:
                    return self._error("预设账户不可用，请切换到手动登录", 401)
                self._json({"token": auth.issue_token(conn, user), "user": user})

    return LocalLedger
