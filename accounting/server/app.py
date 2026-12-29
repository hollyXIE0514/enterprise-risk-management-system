"""HTTP 接口：标准库 http.server，带登录、角色权限与审批。

启动：
    python3 -m server.app --port 8787

演示账号（密码均为 demo1234）：
    chenke   陈可   会计
    wangmin  王敏   复核
    auditor  审计   只读
    admin    管理员 全部权限
"""

from __future__ import annotations

import argparse
import base64
import json
import mimetypes
import os
import secrets
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

from . import attachments, audit, auth, batches, bundles, db, designation, documents, evaluation, gl_post, metrics, mode, period as period_flow, previews, service, sso, tasks, tools

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "prototype"
DEFAULT_DB = ROOT / "server" / "haa.db"

WRITE_ROLES = {"accountant", "admin"}
APPROVE_ROLES = {"reviewer", "admin"}


class Handler(BaseHTTPRequestHandler):
    db_path = DEFAULT_DB
    assistant_writer = None
    server_version = "HAA/0.2"

    def log_message(self, fmt, *args):
        print(f"{self.address_string()} - {fmt % args}")

    # ---------- helpers ----------
    def _record(self, status):
        elapsed = time.perf_counter() - getattr(self, "_started", time.perf_counter())
        metrics.record(urlparse(self.path).path, status, elapsed)

    def _json(self, data, status=200):
        self._record(status)
        payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def _csv(self, text, filename, warnings=0):
        self._record(200)
        payload = ("\ufeff" + text).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/csv; charset=utf-8")
        self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("X-Export-Warnings", str(warnings))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def _file(self, payload: bytes, filename: str, content_type: str, utf8_name: str | None = None):
        self._record(200)
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        disposition = f'attachment; filename="{filename}"'
        if utf8_name:
            disposition += f"; filename*=UTF-8''{quote(utf8_name)}"
        self.send_header("Content-Disposition", disposition)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def _error(self, message, status=400):
        self._json({"error": message}, status)

    def _body(self):
        length = int(self.headers.get("Content-Length") or 0)
        if not length:
            return {}
        raw = self.rfile.read(length)
        try:
            return json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError(f"请求体不是合法 JSON: {exc}") from exc

    def _token(self):
        header = self.headers.get("Authorization") or ""
        if header.lower().startswith("bearer "):
            return header[7:].strip()
        return None

    def _conn(self):
        return db.connect(self.db_path)

    # ---------- routes ----------
    def do_GET(self):
        self._started = time.perf_counter()
        path = unquote(urlparse(self.path).path)
        if not path.startswith("/api/"):
            return self._static(path)

        conn = self._conn()
        try:
            user = auth.resolve(conn, self._token())
            if path == "/api/sso/config":
                return self._json(sso.login_payload())
            if path == "/api/health":
                snap = metrics.snapshot()
                return self._json({"status": "ok", "mode": mode.current(),
                                   "period": db.app_meta(conn, "meta"),
                                   "uptimeSeconds": snap["uptimeSeconds"]})
            if user is None:
                return self._error("未登录或会话已过期", 401)
            if path == "/api/audit/restore-records":
                query = parse_qs(urlparse(self.path).query)
                return self._json(service.audit_restore_records(
                    conn,
                    archive_id=(query.get("archiveId") or [None])[0],
                    period=(query.get("period") or [None])[0],
                    created_by=(query.get("createdBy") or [None])[0],
                    date_from=(query.get("dateFrom") or [None])[0],
                    date_to=(query.get("dateTo") or [None])[0],
                ))
            if path == "/api/audit/restore-records/export.xlsx":
                query = parse_qs(urlparse(self.path).query)
                filters = {"archiveId": (query.get("archiveId") or [None])[0],
                           "period": (query.get("period") or [None])[0],
                           "createdBy": (query.get("createdBy") or [None])[0],
                           "dateFrom": (query.get("dateFrom") or [None])[0],
                           "dateTo": (query.get("dateTo") or [None])[0]}
                from . import restore_record_export
                payload = restore_record_export.xlsx(conn, filters)
                return self._file(payload, "audit-restore-records.xlsx",
                                  "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                  "审计包恢复记录.xlsx")
            if path == "/api/audit/restore-records/export.docx":
                query = parse_qs(urlparse(self.path).query)
                filters = {"archiveId": (query.get("archiveId") or [None])[0],
                           "period": (query.get("period") or [None])[0],
                           "createdBy": (query.get("createdBy") or [None])[0],
                           "dateFrom": (query.get("dateFrom") or [None])[0],
                           "dateTo": (query.get("dateTo") or [None])[0]}
                from . import restore_record_export
                payload = restore_record_export.docx(conn, filters)
                return self._file(payload, "audit-restore-records.docx",
                                  "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                                  "审计包恢复记录.docx")
            if path == "/api/scenarios/export.xlsx" or path == "/api/scenarios/export.docx":
                query = parse_qs(urlparse(self.path).query)
                payload = {k: (query.get(k) or [None])[0] for k in ("code", "fx", "commodity", "rateBps") if query.get(k)}
                if "code" not in payload:
                    payload = {k: float(v) for k, v in payload.items() if v is not None}
                from . import scenario_export
                if path.endswith(".xlsx"):
                    data = scenario_export.xlsx(conn, payload, user)
                    return self._file(data, "scenario-analysis.xlsx",
                                      "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                      "情景分析结果.xlsx")
                data = scenario_export.docx(conn, payload, user)
                return self._file(data, "scenario-analysis.docx",
                                  "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                                  "情景分析结果.docx")
            if path in ("/api/scenarios/group/export.xlsx", "/api/scenarios/group/export.docx"):
                query = parse_qs(urlparse(self.path).query)
                payload = {k: (query.get(k) or [None])[0] for k in ("code", "fx", "commodity", "rateBps") if query.get(k)}
                if "code" not in payload:
                    payload = {k: float(v) for k, v in payload.items() if v is not None}
                from . import scenario_export
                if path.endswith(".xlsx"):
                    data = scenario_export.group_xlsx(conn, payload, user)
                    return self._file(data, "group-scenario.xlsx",
                                      "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                      "集团情景结果.xlsx")
                data = scenario_export.group_docx(conn, payload, user)
                return self._file(data, "group-scenario.docx",
                                  "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                                  "集团情景结果.docx")
            if path == "/api/designation/recommend":
                query = parse_qs(urlparse(self.path).query)
                return self._json(designation.recommend(
                    conn,
                    (query.get("exposureId") or [""])[0],
                    (query.get("instrumentKind") or [None])[0],
                ))
            return self._api_get(conn, path, user)
        except PermissionError as exc:
            return self._error(str(exc) or "无权访问", 403)
        except KeyError as exc:
            return self._error(f"关系不存在: {exc.args[0]}", 404)
        except ValueError as exc:
            return self._error(str(exc), 400)
        finally:
            conn.close()

    def do_POST(self):
        self._started = time.perf_counter()
        path = unquote(urlparse(self.path).path)
        if not path.startswith("/api/"):
            return self._error("Not found", 404)

        conn = self._conn()
        try:
            body = self._body()

            if path == "/api/sso/callback":
                return self._json(sso.callback(conn, body.get("code", ""), body.get("state", "")))

            if path == "/api/login":
                user = auth.authenticate(conn, body.get("username", ""), body.get("password", ""))
                if user is None:
                    return self._error("用户名或密码错误", 401)
                token = auth.issue_token(conn, user)
                return self._json({"token": token, "user": user})

            user = auth.resolve(conn, self._token())
            if user is None:
                return self._error("未登录或会话已过期", 401)

            if path == "/api/logout":
                auth.revoke(conn, self._token())
                return self._json({"ok": True})

            if path == "/api/audit/import-package":
                raw = body.get("contentBase64", "")
                if not raw:
                    raise ValueError("请上传审计包 ZIP 或 JSON")
                try:
                    payload = base64.b64decode(raw)
                except Exception as exc:
                    raise ValueError("审计包文件解码失败") from exc
                return self._json(service.import_audit_package(
                    conn, payload, body.get("filename") or "upload", user), 201)

            if path.startswith("/api/audit/archives/") and path.endswith("/restore"):
                archive_id = path.split("/")[4]
                return self._json(service.restore_audit_archive(
                    conn, archive_id, user, bool(body.get("apply")), body.get("relationIds") or None))

            if path == "/api/audit/verify-package":
                raw = body.get("contentBase64", "")
                if not raw:
                    raise ValueError("请上传审计包 ZIP 或 JSON")
                try:
                    payload = base64.b64decode(raw)
                except Exception as exc:
                    raise ValueError("审计包文件解码失败") from exc
                result = service.verify_audit_upload(payload, conn)
                audit.append(conn, user["name"], "校验审计包", "audit", body.get("filename") or "upload",
                             result.get("message", ""))
                conn.commit()
                return self._json(result)

            if path == "/api/assistant":
                from . import assistant
                if isinstance(body,dict) and body.get("online"):
                    host = f"127.0.0.1:{self.server.server_port}"
                    if (self.headers.get("Host") != host or self.headers.get("Origin") != "http://"+host
                            or self.headers.get("X-Workbench") != "accounting-review"
                            or self.headers.get_content_type() != "application/json"):
                        return self._error("请从本机账簿确认在线解读",403)
                return self._json(assistant.answer(conn,user,body,self.assistant_writer))

            if path == "/api/attachments":
                self._require(user, WRITE_ROLES)
                item = attachments.add(conn, body.get("objectType", ""), body.get("objectId", ""),
                                       body.get("filename", ""), body.get("contentType", ""),
                                       body.get("contentBase64", ""), user,
                                       body.get("category", "other"), bool(body.get("isFinal")))
                return self._json(item, 201)

            if path == "/api/imports/preview":
                self._require(user, WRITE_ROLES)
                kind = body.get("kind", "")
                text = body.get("csv", "")
                period = body.get("period") or (db.app_meta(conn, "meta") or {}).get("asOf", "")[:7]
                if kind == "exposure":
                    result = previews.preview_exposures(conn, text, user)
                elif kind == "instrument":
                    result = previews.preview_instruments(conn, text)
                elif kind == "valuation":
                    result = previews.preview_valuations(conn, text)
                elif kind == "gl":
                    result = previews.preview_gl(conn, text, period)
                else:
                    raise ValueError("不支持的导入类型")
                return self._json(result)

            if path == "/api/gl/post-batches":
                self._require(user, WRITE_ROLES)
                period = body.get("period") or (db.app_meta(conn, "meta") or {}).get("asOf", "")[:7]
                return self._json(gl_post.create_batch(conn, period, user), 201)

            if path.startswith("/api/gl/post-batches/") and path.endswith("/retry"):
                self._require(user, WRITE_ROLES)
                return self._json(gl_post.retry_batch(conn, path.split("/")[4], user))
            if path.startswith("/api/gl/post-batches/") and path.endswith("/confirm"):
                self._require(user, WRITE_ROLES)
                return self._json(gl_post.confirm_batch(conn, path.split("/")[4], user))
            if path.startswith("/api/gl/post-batches/") and path.endswith("/fail"):
                self._require(user, WRITE_ROLES)
                return self._json(gl_post.fail_batch(conn, path.split("/")[4], body.get("reason", ""), user))

            if path.startswith("/api/attachments/") and path.endswith("/final"):
                self._require(user, WRITE_ROLES)
                return self._json(attachments.set_final(conn, path.split("/")[3], user))

            if path.startswith("/api/imports/") and path.endswith("/rollback"):
                self._require(user, WRITE_ROLES)
                return self._json(batches.rollback(conn, path.split("/")[3], user))

            if path == "/api/settings/scenario":
                self._require(user, {"admin"})
                return self._json(service.set_scenario_settings(conn, body, user))
            if path == "/api/settings/approval":
                self._require(user, {"admin"})
                return self._json(service.set_approval_threshold(conn, body.get("dualThreshold"), user))
            if path == "/api/settings/period":
                self._require(user, {"admin"})
                return self._json(service.set_reporting_period(conn, body, user))
            if path == "/api/settings/ratio-policy":
                self._require(user, {"admin"})
                return self._json(service.set_ratio_control_policy(conn, body, user))
            if path == "/api/users":
                self._require(user, {"admin"})
                return self._json(service.create_user_admin(conn, body, user), 201)

            if path.startswith("/api/users/") and path.endswith("/password"):
                self._require(user, {"admin"})
                service.reset_user_password(conn, path.split("/")[3], body.get("password", ""), user)
                return self._json({"ok": True})
            if path.startswith("/api/users/") and path.endswith("/active"):
                self._require(user, {"admin"})
                service.set_user_active(conn, path.split("/")[3], bool(body.get("active")), user)
                return self._json({"ok": True})
            if path.startswith("/api/users/") and path.endswith("/entities"):
                self._require(user, {"admin"})
                service.set_user_entities(conn, path.split("/")[3], body.get("entityIds") or [], user)
                return self._json({"ok": True})

            if path.startswith("/api/entities/") and path.endswith("/parent"):
                self._require(user, {"admin"})
                return self._json(service.set_entity_parent(conn, path.split("/")[3], body.get("parentId"), user))
            if path == "/api/entities":
                self._require(user, {"admin"})
                return self._json(service.create_entity(conn, body, user), 201)

            if path == "/api/bundles/import":
                self._require(user, WRITE_ROLES)
                package = body.get("package") if isinstance(body.get("package"), dict) else body
                # 编排契约（集成说明 6.3）：Idempotency-Key 幂等重放；X-Actor-Id 记录真实操作人。
                idem_key = self.headers.get("Idempotency-Key")
                actor = self.headers.get("X-Actor-Id")
                conn.execute(
                    "CREATE TABLE IF NOT EXISTS idempotency_cache "
                    "(key TEXT PRIMARY KEY, status INTEGER, response_json TEXT NOT NULL, created_at TEXT)",
                )
                if idem_key:
                    cached = conn.execute(
                        "SELECT status, response_json FROM idempotency_cache WHERE key = ?",
                        (idem_key,),
                    ).fetchone()
                    if cached is not None:
                        replay = json.loads(cached["response_json"])
                        replay["idempotent_replay"] = True
                        return self._json(replay, cached["status"])
                result = bundles.import_package(conn, package, user, actor=actor)
                if idem_key:
                    try:
                        conn.execute(
                            "INSERT INTO idempotency_cache (key, status, response_json, created_at) "
                            "VALUES (?, ?, ?, ?)",
                            (idem_key, 201, json.dumps(result, ensure_ascii=False, default=str),
                             time.strftime('%Y-%m-%dT%H:%M:%S')),
                        )
                        conn.commit()
                    except Exception:
                        conn.rollback()
                return self._json(result, 201)

            if path == "/api/bundles/export":
                ids = body.get("relationIds")
                return self._json(bundles.export_bundle(conn, ids))

            if path == "/api/evaluation/run":
                return self._json(evaluation.run_suite())

            if path == "/api/scenarios":
                return self._json(service.scenario_analysis(conn, body, user))
            if path == "/api/scenarios/group":
                return self._json(service.group_scenario_analysis(conn, body, user))
            if path.startswith("/api/scenarios/alerts/") and path.endswith("/state"):
                return self._json(service.set_scenario_alert_state(
                    conn, path.split("/")[4], body.get("action", ""), body.get("note", ""), user))

            if path == "/api/tasks/month-end":
                self._require(user, WRITE_ROLES)
                return self._json(tasks.month_end(conn, user, bool(body.get("dryRun"))))

            if path == "/api/mode":
                self._require(user, {"admin"})
                return self._json(mode.set_mode(conn, body.get("mode", ""), user))

            if path == "/api/period/pipeline":
                self._require(user, WRITE_ROLES)
                return self._json(period_flow.pipeline(conn, user, execute=True))

            if path.startswith("/api/tools/"):
                name = path.split("/")[3]
                return self._json(tools.execute(conn, name, body, user))

            if path.startswith("/api/consolidation/suggestions/") and path.endswith("/accept") and path != "/api/consolidation/suggestions/accept":
                self._require(user, WRITE_ROLES)
                return self._json(service.accept_elimination(
                    conn, path.split("/")[4], user, body.get("amount"), body.get("note", "")))

            if path == "/api/consolidation/suggestions/accept":
                self._require(user, WRITE_ROLES)
                return self._json(service.accept_eliminations(conn, body.get("suggestionIds") or [], user))

            if path == "/api/consolidation/reports/compare":
                return self._json(service.compare_consolidation_reports(conn, body.get("leftId"), body.get("rightId")))

            if path == "/api/consolidation/reports":
                self._require(user, WRITE_ROLES)
                return self._json(service.save_consolidation_report(conn, user, body.get("note", "")), 201)

            if path == "/api/consolidation/eliminations":
                self._require(user, WRITE_ROLES)
                return self._json(service.add_elimination(conn, body, user), 201)

            if path == "/api/relations/net-investment":
                self._require(user, WRITE_ROLES)
                return self._json(service.create_net_investment(conn, body, user), 201)

            if path == "/api/relations":
                self._require(user, WRITE_ROLES)
                return self._json(service.create_relation(conn, body, actor=user["name"]), 201)

            if path.startswith("/api/relations/") and path.endswith("/test"):
                self._require(user, WRITE_ROLES)
                relation_id = path.split("/")[3]
                return self._json(service.run_test(conn, relation_id, actor=user["name"]))

            if path == "/api/market/refresh":
                self._require(user, WRITE_ROLES)
                return self._json(service.refresh_market(conn, user))
            if path == "/api/market/snapshot":
                self._require(user, WRITE_ROLES)
                return self._json(service.import_market_snapshot(conn, body, user))

            if path == "/api/valuations/import":
                self._require(user, WRITE_ROLES)
                rows = service.parse_valuation_csv(body.get("csv", ""))
                return self._json(service.import_valuations(conn, rows, user))

            if path == "/api/instruments/import":
                self._require(user, WRITE_ROLES)
                rows = service.parse_instrument_csv(body.get("csv", ""))
                return self._json(service.import_instruments(conn, rows, user))

            if path.startswith("/api/exposures/") and path.endswith("/counterparty"):
                self._require(user, WRITE_ROLES)
                return self._json(service.set_exposure_counterparty(conn, path.split("/")[3], body, user))

            if path == "/api/exposures/import":
                self._require(user, WRITE_ROLES)
                rows = service.parse_exposure_csv(body.get("csv", ""))
                return self._json(service.import_exposures(conn, rows, user))

            if path == "/api/gl/import":
                self._require(user, WRITE_ROLES)
                rows = service.parse_gl_csv(body.get("csv", ""))
                return self._json(service.import_gl(conn, body.get("period", ""), rows, user))

            if path == "/api/closing/close":
                self._require(user, APPROVE_ROLES)
                return self._json(service.close_period(conn, user))
            if path == "/api/closing/reopen":
                self._require(user, APPROVE_ROLES)
                return self._json(service.reopen_period(conn, user, body.get("reason", "")))

            if path.startswith("/api/relations/") and path.endswith("/edit"):
                self._require(user, WRITE_ROLES)
                relation_id = path.split("/")[3]
                return self._json(service.update_relation(conn, relation_id, body, user))

            if path.startswith("/api/relations/") and path.endswith("/valuation/adopt"):
                self._require(user, WRITE_ROLES)
                relation_id = path.split("/")[3]
                return self._json(service.adopt_valuation(
                    conn, relation_id, body.get("source", ""), body.get("asOf", ""), user))

            if path.startswith("/api/relations/") and path.endswith("/dispose"):
                self._require(user, APPROVE_ROLES)
                relation_id = path.split("/")[3]
                return self._json(service.dispose_net_investment(
                    conn, relation_id, body.get("portion", 1), user, body.get("reason", "")))

            if path.startswith("/api/relations/") and path.endswith("/amortization"):
                self._require(user, WRITE_ROLES)
                relation_id = path.split("/")[3]
                return self._json(service.build_amortization(
                    conn, relation_id, user, body.get("rate"), body.get("months")), 201)

            if path.startswith("/api/relations/") and path.endswith("/rebalance"):
                self._require(user, APPROVE_ROLES)
                relation_id = path.split("/")[3]
                return self._json(service.rebalance(
                    conn, relation_id, body.get("side", "instrument"),
                    body.get("newNotional"), user, body.get("reason", "")))

            if path.startswith("/api/relations/") and path.endswith("/terminate"):
                self._require(user, APPROVE_ROLES)
                relation_id = path.split("/")[3]
                return self._json(service.terminate(
                    conn, relation_id, body.get("treatment", "retain"),
                    user, body.get("reason", ""), body.get("portion", 1),
                    body.get("forecastProbable")))

            if path.startswith("/api/relations/") and path.endswith("/document/review"):
                self._require(user, APPROVE_ROLES)
                relation_id = path.split("/")[3]
                return self._json(service.review_document(conn, relation_id, user))

            if path.startswith("/api/relations/") and path.endswith("/hedge-cost/reclassify"):
                self._require(user, WRITE_ROLES)
                return self._json(service.reclassify_hedge_cost(
                    conn, path.split("/")[3], body.get("amount"), body.get("target", "pl"), user))
            if path.startswith("/api/relations/") and path.endswith("/reserve/reclassify"):
                self._require(user, WRITE_ROLES)
                relation_id = path.split("/")[3]
                return self._json(service.reclassify_reserve(
                    conn, relation_id, body.get("amount"), body.get("target", "pl"), user))

            if path.startswith("/api/relations/") and path.endswith("/ineffective-analysis"):
                self._require(user, WRITE_ROLES | APPROVE_ROLES)
                relation_id = path.split("/")[3]
                return self._json(service.set_ineffective_analysis(conn, relation_id, body, user))

            if path.startswith("/api/relations/") and path.endswith("/effectiveness-method"):
                self._require(user, WRITE_ROLES | APPROVE_ROLES)
                relation_id = path.split("/")[3]
                return self._json(service.set_effectiveness_method(conn, relation_id, body, user))

            if path.startswith("/api/relations/") and path.endswith("/entries/review"):
                self._require(user, APPROVE_ROLES)
                relation_id = path.split("/")[3]
                return self._json(service.review_entries(conn, relation_id, user))

            if path.startswith("/api/relations/") and path.endswith("/entries"):
                self._require(user, WRITE_ROLES)
                relation_id = path.split("/")[3]
                return self._json(service.generate_entries(conn, relation_id, user), 201)

            if path.startswith("/api/relations/") and path.endswith("/revalue"):
                self._require(user, WRITE_ROLES)
                relation_id = path.split("/")[3]
                return self._json(service.revalue(conn, relation_id, user))

            if path.startswith("/api/relations/") and path.endswith("/approve"):
                self._require(user, APPROVE_ROLES)
                relation_id = path.split("/")[3]
                return self._json(
                    service.approve(conn, relation_id, user, body.get("decision", ""), body.get("comment", ""))
                )

            return self._error("Not found", 404)
        except PermissionError as exc:
            return self._error(str(exc) or "无权执行该操作", 403)
        except KeyError as exc:
            return self._error(f"关系不存在: {exc.args[0]}", 404)
        except ValueError as exc:
            return self._error(str(exc), 400)
        finally:
            conn.close()

    def _require(self, user, roles):
        if user["role"] not in roles:
            raise PermissionError("当前角色无权执行该操作")

    def _api_get(self, conn, path, user):
        if path == "/api/assistant":
            if not self.assistant_writer:
                return self._json({"enabled":False})
            from simulation.online import configuration
            return self._json(dict(enabled=True,**configuration().public()))
        if path == "/api/me":
            return self._json({"user": user})
        if path == "/api/disclosure/export.xlsx":
            from . import disclosure_export
            period = (db.app_meta(conn, "meta") or {}).get("asOf", "")[:7]
            payload = disclosure_export.xlsx(conn, user)
            return self._file(payload, f"disclosure-{period}.xlsx",
                              "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                              f"披露报告_{period}.xlsx")
        if path == "/api/disclosure/export.docx":
            from . import disclosure_export
            period = (db.app_meta(conn, "meta") or {}).get("asOf", "")[:7]
            payload = disclosure_export.docx(conn, user)
            return self._file(payload, f"disclosure-{period}.docx",
                              "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                              f"披露报告_{period}.docx")
        if path == "/api/scenarios/alerts/export.xlsx":
            from . import alert_export
            payload = alert_export.xlsx(conn, user)
            return self._file(payload, "scenario-alerts.xlsx",
                              "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                              "情景预警处理报表.xlsx")
        if path == "/api/scenarios/alerts/export.docx":
            from . import alert_export
            payload = alert_export.docx(conn, user)
            return self._file(payload, "scenario-alerts.docx",
                              "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                              "情景预警处理报表.docx")
        if path == "/api/scenarios":
            return self._json({"scenarios": service.scenario_definitions()})
        if path == "/api/periods":
            return self._json(service.periods(conn, user))
        if path == "/api/period/pipeline":
            return self._json(period_flow.pipeline(conn, user))

        if path == "/api/bootstrap":
            data = service.bootstrap(conn, user)
            data["pipeline"] = period_flow.pipeline(conn, user)
            data["user"] = user
            data["lastTask"] = tasks.last_run(conn)
            data["inbox"] = service.inbox(conn, user)
            return self._json(data)
        if path == "/api/relations":
            return self._json([service.relation_dict(conn, r) for r in service._relation_rows(conn)])
        if path.startswith("/api/relations/") and path.endswith("/lineage"):
            relation_id = path.split("/")[3]
            return self._json(service.relation_lineage(conn, relation_id))
        if path.startswith("/api/relations/") and path.endswith("/audit-package.zip"):
            relation_id = path.split("/")[3]
            payload = service.audit_zip(conn, user=user, relation_id=relation_id)
            return self._file(payload, f"audit-package-{relation_id}.zip", "application/zip",
                              f"审计包_{relation_id}.zip")
        if path.startswith("/api/relations/") and path.endswith("/audit-package"):
            relation_id = path.split("/")[3]
            package = service.relation_lineage(conn, relation_id)
            service.register_audit_package(conn, package, "relation", user, f"audit-package-{relation_id}.json")
            payload = json.dumps(package, ensure_ascii=False, indent=2).encode("utf-8")
            return self._file(payload, f"audit-package-{relation_id}.json",
                              "application/json; charset=utf-8", f"审计包_{relation_id}.json")
        if path == "/api/audit/period-package.zip":
            payload = service.audit_zip(conn, "period", user)
            return self._file(payload, "period-audit.zip", "application/zip", "期间审计包.zip")
        if path == "/api/audit/period-package-by-entity.zip":
            payload = service.audit_zip_by_entity(conn, "period", user)
            return self._file(payload, "period-audit-by-entity.zip", "application/zip", "期间审计包_按主体.zip")
        if path == "/api/audit/group-package-by-entity.zip":
            payload = service.audit_zip_by_entity(conn, "group", user)
            return self._file(payload, "group-audit-by-entity.zip", "application/zip", "集团审计包_按主体.zip")
        if path == "/api/audit/group-package.zip":
            payload = service.audit_zip(conn, "group", user)
            return self._file(payload, "group-audit.zip", "application/zip", "集团审计包.zip")
        if path == "/api/audit/period-package":
            package = service.audit_package(conn, "period", user)
            service.register_audit_package(conn, package, "period", user, f"audit-period-{package['period']}.json")
            payload = json.dumps(package, ensure_ascii=False, indent=2).encode("utf-8")
            return self._file(payload, f"audit-period-{package['period']}.json",
                              "application/json; charset=utf-8", f"期间审计包_{package['period']}.json")
        if path == "/api/audit/group-package":
            package = service.audit_package(conn, "group", user)
            service.register_audit_package(conn, package, "group", user, f"audit-group-{package['period']}.json")
            payload = json.dumps(package, ensure_ascii=False, indent=2).encode("utf-8")
            return self._file(payload, f"audit-group-{package['period']}.json",
                              "application/json; charset=utf-8", f"集团审计包_{package['period']}.json")
        if path == "/api/memos/batch.zip":
            payload = documents.memo_batch_zip(conn)
            return self._file(payload, "memos-batch.zip", "application/zip", "指定备忘录批量.zip")
        if path == "/api/audit/restore-records":
            return self._json(service.audit_restore_records(conn))
        if path == "/api/audit/restore-records/export.xlsx":
            from . import restore_record_export
            payload = restore_record_export.xlsx(conn)
            return self._file(payload, "audit-restore-records.xlsx",
                              "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                              "审计包恢复记录.xlsx")
        if path == "/api/audit/restore-records/export.docx":
            from . import restore_record_export
            payload = restore_record_export.docx(conn)
            return self._file(payload, "audit-restore-records.docx",
                              "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                              "审计包恢复记录.docx")
        if path == "/api/audit/archives":
            return self._json(service.audit_archives(conn))
        if path.startswith("/api/audit/archives/") and path.endswith("/restore-report.xlsx"):
            from . import audit_restore_report
            archive_id = path.split("/")[4]
            payload = audit_restore_report.xlsx(conn, archive_id, user)
            return self._file(payload, f"restore-report-{archive_id}.xlsx",
                              "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                              f"审计包恢复报告_{archive_id}.xlsx")
        if path.startswith("/api/audit/archives/") and path.endswith("/restore-report.docx"):
            from . import audit_restore_report
            archive_id = path.split("/")[4]
            payload = audit_restore_report.docx(conn, archive_id, user)
            return self._file(payload, f"restore-report-{archive_id}.docx",
                              "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                              f"审计包恢复报告_{archive_id}.docx")
        if path.startswith("/api/audit/archives/") and path.endswith("/restore-diff.xlsx"):
            from . import audit_restore_export
            archive_id = path.split("/")[4]
            payload = audit_restore_export.xlsx(conn, archive_id, user)
            return self._file(payload, f"restore-diff-{archive_id}.xlsx",
                              "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                              f"恢复差异_{archive_id}.xlsx")
        if path.startswith("/api/audit/archives/") and path.endswith("/restore-diff.docx"):
            from . import audit_restore_export
            archive_id = path.split("/")[4]
            payload = audit_restore_export.docx(conn, archive_id, user)
            return self._file(payload, f"restore-diff-{archive_id}.docx",
                              "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                              f"恢复差异_{archive_id}.docx")
        if path.startswith("/api/audit/archives/") and path.endswith("/download"):
            archive_id = path.split("/")[4]
            archive = service.get_audit_archive(conn, archive_id)
            payload = json.dumps(archive, ensure_ascii=False, indent=2).encode("utf-8")
            return self._file(payload, f"audit-archive-{archive_id}.json",
                              "application/json; charset=utf-8", f"审计包归档_{archive_id}.json")
        if path == "/api/audit/registry":
            return self._json(service.audit_registry(conn))
        if path == "/api/audit":
            return self._json(service.audit_log(conn))
        if path == "/api/closing":
            return self._json(service.closing_checklist(conn, user))
        if path == "/api/bundles/sample":
            sample = json.loads((ROOT / "examples" / "upstream-package.synthetic.json").read_text(encoding="utf-8"))
            return self._json(sample)
        if path == "/api/consolidation/eliminations/export.xlsx":
            from . import elimination_export
            payload = elimination_export.xlsx(conn, user)
            return self._file(payload, "eliminations.xlsx",
                              "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                              "多币种合并抵销明细.xlsx")
        if path == "/api/consolidation/eliminations/export.docx":
            from . import elimination_export
            payload = elimination_export.docx(conn, user)
            return self._file(payload, "eliminations.docx",
                              "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                              "多币种合并抵销明细.docx")
        if path.startswith("/api/consolidation/reports/compare/") and path.endswith("/export.xlsx"):
            parts = path.split("/")
            from . import consolidation_compare_export
            payload = consolidation_compare_export.xlsx(conn, parts[5], parts[6])
            return self._file(payload, "consolidation-compare.xlsx",
                              "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                              "合并报表版本差异.xlsx")
        if path.startswith("/api/consolidation/reports/compare/") and path.endswith("/export.docx"):
            parts = path.split("/")
            from . import consolidation_compare_export
            payload = consolidation_compare_export.docx(conn, parts[5], parts[6])
            return self._file(payload, "consolidation-compare.docx",
                              "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                              "合并报表版本差异.docx")
        if path == "/api/consolidation/reports":
            return self._json(service.consolidation_reports(conn))
        if path.startswith("/api/consolidation/reports/") and path.endswith("/download"):
            report_id = path.split("/")[4]
            payload = json.dumps(service.get_consolidation_report(conn, report_id),
                                 ensure_ascii=False, indent=2).encode("utf-8")
            return self._file(payload, f"consolidation-{report_id}.json", "application/json; charset=utf-8",
                              f"合并报表版本_{report_id}.json")
        if path == "/api/consolidation/export.xlsx":
            from . import consolidation_export
            payload = consolidation_export.xlsx(conn)
            return self._file(payload, "consolidated-report.xlsx",
                              "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                              "合并报表.xlsx")
        if path == "/api/consolidation/export.docx":
            from . import consolidation_export
            payload = consolidation_export.docx(conn)
            return self._file(payload, "consolidated-report.docx",
                              "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                              "合并报表.docx")
        if path == "/api/consolidation":
            return self._json(service.consolidation(conn, user))
        if path.startswith("/api/consolidation/entities/") and len(path.split("/")) == 5:
            return self._json(service.consolidation_entity_detail(conn, path.split("/")[4], user))
        if path == "/api/rule-packs":
            return self._json(service.list_rule_packs(conn))
        if path == "/api/metrics":
            snap = metrics.snapshot()
            snap["business"] = metrics.business_counts(conn)
            return self._json(snap)
        if path == "/api/audit/verify":
            return self._json(audit.verify(conn))
        if path == "/api/inbox":
            return self._json(service.inbox(conn, user))
        if path == "/api/tools":
            return self._json(tools.list_tools())
        if path == "/api/net-exposures":
            return self._json(service.net_exposures(conn))
        if path == "/api/consolidated-exposures":
            return self._json(service.consolidated_net_exposures(conn, user))
        if path == "/api/translation-reserve":
            return self._json(service.translation_differences(conn, user))
        if path == "/api/translation-reconciliation":
            return self._json(service.translation_reconciliation(conn, user))
        if path == "/api/hedge-costs":
            return self._json(service.hedge_cost_report(conn, user))
        if path == "/api/hedge-cost-ledger":
            return self._json(service.hedge_cost_ledger_report(conn, user))
        if path.startswith("/api/gl/post-batches/") and path.endswith("/csv"):
            batch_id = path.split("/")[4]
            filename, text = gl_post.get_csv(conn, batch_id)
            return self._csv(text, filename, 0)
        if path == "/api/gl/post-batches":
            return self._json(gl_post.list_batches(conn))
        if path.startswith("/api/attachments/") and len(path.split("/")) == 4:
            item = attachments.get(conn, path.split("/")[3])
            return self._file(item["data"], "attachment.bin", item["contentType"], item["filename"])
        if path == "/api/attachments":
            query = parse_qs(urlparse(self.path).query)
            object_type = (query.get("objectType") or ["relation"])[0]
            object_id = (query.get("objectId") or [""])[0]
            return self._json(attachments.list_for(conn, object_type, object_id))
        if path.startswith("/api/gl/post-batches/") and path.endswith("/csv"):
            batch_id = path.split("/")[4]
            filename, text = gl_post.get_csv(conn, batch_id)
            return self._csv(text, filename, 0)
        if path == "/api/gl/post-batches":
            return self._json(gl_post.list_batches(conn))
        if path.startswith("/api/attachments/") and len(path.split("/")) == 4:
            item = attachments.get(conn, path.split("/")[3])
            return self._file(item["data"], "attachment.bin", item["contentType"], item["filename"])
        if path == "/api/attachments":
            query = parse_qs(urlparse(self.path).query)
            object_type = (query.get("objectType") or ["relation"])[0]
            object_id = (query.get("objectId") or [""])[0]
            return self._json(attachments.list_for(conn, object_type, object_id))
        if path == "/api/imports":
            return self._json(batches.list_batches(conn))
        if path == "/api/users":
            self._require(user, {"admin"})
            return self._json(service.list_users(conn))
        if path == "/api/entities":
            self._require(user, {"admin"})
            return self._json(service.list_entities(conn))
        if path == "/api/entity-hierarchy":
            return self._json(service.entity_hierarchy(conn))
        if path == "/api/quality/exceptions":
            return self._json(service.quality_exceptions(conn, user))
        if path == "/api/data-quality/export":
            payload = json.dumps(service.data_quality(conn), ensure_ascii=False, indent=2).encode("utf-8")
            return self._file(payload, "data-quality.json", "application/json; charset=utf-8")
        if path == "/api/data-quality":
            return self._json(service.data_quality(conn, user))
        if path == "/api/valuations/template":
            return self._csv(service.valuation_template_csv(), "valuation_template.csv", 0)
        if path == "/api/valuations/reconcile":
            query = parse_qs(urlparse(self.path).query)
            period = (query.get("period") or [None])[0]
            return self._json(service.reconcile_valuations(conn, period, user))
        if path == "/api/instruments/template":
            return self._csv(service.instrument_template_csv(), "instrument_template.csv", 0)
        if path == "/api/instruments":
            return self._json(service.list_instruments(conn))
        if path == "/api/exposures/template":
            return self._csv(service.exposure_template_csv(), "exposure_template.csv", 0)
        if path == "/api/gl/template":
            return self._csv(service.gl_template_csv(), "gl_template.csv", 0)
        if path == "/api/gl/reconcile":
            query = parse_qs(urlparse(self.path).query)
            period = (query.get("period") or [None])[0]
            return self._json(service.reconcile_gl(conn, period))
        if path == "/api/exports/entries":
            query = parse_qs(urlparse(self.path).query)
            period = (query.get("period") or [None])[0]
            if not period:
                meta = db.app_meta(conn, "meta") or {}
                period = (meta.get("asOf") or "")[:7]
            text, warnings, count = service.export_entries_csv(conn, period=period)
            return self._csv(text, f"haa-entries-{period}.csv", warnings)
        if path == "/api/market":
            mkt = service.market(conn)
            return self._json({
                "as_of": mkt.as_of.isoformat(),
                "fx_spot": {k: float(v) for k, v in mkt.fx_spot.items()},
                "fx_forward": {k: float(v) for k, v in mkt.fx_forward.items()},
                "commodity": {k: float(v) for k, v in mkt.commodity.items()},
                "rates": {k: float(v) for k, v in mkt.rates.items()},
            })
        parts = path.strip("/").split("/")
        if len(parts) >= 3 and parts[1] == "relations":
            relation_id = parts[2]
            if len(parts) == 4 and parts[3] == "report":
                return self._json(service.report(conn, relation_id))
            if len(parts) == 4 and parts[3] == "entries":
                return self._json(service.get_relation(conn, relation_id)["entries"])
            if len(parts) == 4 and parts[3] == "memo.docx":
                payload = documents.build_memo_docx(conn, relation_id)
                return self._file(payload, f"memo-{relation_id}.docx",
                                  "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
            if len(parts) == 4 and parts[3] == "reserve.csv":
                return self._csv(service.reserve_csv(conn, relation_id), f"reserve-{relation_id}.csv", 0)
            if len(parts) == 4 and parts[3] == "memo":
                return self._json(documents.build_memo(conn, relation_id))
            if len(parts) == 4 and parts[3] == "amortization":
                return self._json(service.amortization_view(conn, relation_id))
            if len(parts) == 5 and parts[3] == "entries" and parts[4] == "export":
                text, warnings, count = service.export_entries_csv(conn, relation_id=relation_id)
                return self._csv(text, f"haa-entries-{relation_id}.csv", warnings)
            return self._json(service.get_relation(conn, relation_id))
        return self._error("Not found", 404)

    def _static(self, path):
        rel = path.lstrip("/") or "index.html"
        target = (STATIC / rel).resolve()
        if not str(target).startswith(str(STATIC.resolve())) or not target.is_file():
            return self._error("Not found", 404)
        content = target.read_bytes()
        mime = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        if mime.startswith("text/") or mime in ("application/javascript", "application/json"):
            mime += "; charset=utf-8"
        self._record(200)
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(content)


def env_config() -> dict:
    return {
        "host": os.environ.get("HAA_HOST", "127.0.0.1"),
        "port": int(os.environ.get("HAA_PORT", "8787")),
        "db": os.environ.get("HAA_DATABASE_URL") or os.environ.get("HAA_DB") or str(DEFAULT_DB),
    }


def main(argv=None):
    config = env_config()
    parser = argparse.ArgumentParser(description="HAA 套期会计智能体接口")
    parser.add_argument("--host", default=config["host"])
    parser.add_argument("--port", type=int, default=config["port"])
    parser.add_argument("--db", default=None, help="SQLite 文件路径；PostgreSQL 用 HAA_DATABASE_URL")
    parser.add_argument("--reset", action="store_true", help="重建数据库并重新灌入演示数据")
    parser.add_argument("--no-demo", action="store_true", help="空库初始化，不灌演示数据")
    parser.add_argument("--full-seed", action="store_true", help="补齐净投资和示例附件的完整演示数据")
    parser.add_argument("--scenario", action="store_true", help="用宁波海辰虚构场景初始化演示数据")
    parser.add_argument("--lab", action="store_true", help="初始化手动实验环境：杭州云帆主体，无敞口和关系")
    args = parser.parse_args(argv)

    db_target = args.db or config["db"]
    if args.reset:
        db.reset(db_target)
    admin_password = os.environ.get("HAA_ADMIN_PASSWORD")
    generated_password = None
    if args.no_demo and not admin_password:
        generated_password = secrets.token_urlsafe(12)
        admin_password = generated_password
    if args.scenario:
        conn = db.init(db_target, demo=False, admin_password=admin_password or "demo1234")
        from . import seed_scenario

        summary = seed_scenario.apply(conn)
        print(f"演示场景：{summary}")
    elif args.lab:
        conn = db.init(db_target, demo=False, admin_password=admin_password or "demo1234")
        from . import seed_lab

        summary = seed_lab.apply(conn)
        print(f"手动实验环境：{summary}")
    else:
        conn = db.init(db_target, demo=not args.no_demo, admin_password=admin_password)
    if args.full_seed and not args.no_demo and not args.scenario and not args.lab:
        from . import seed_full

        try:
            summary = seed_full.apply(conn)
            print(f"完整演示数据：净投资 {summary['relation'] or '已存在'}，新增附件 {summary['attachments']} 个")
        except Exception as exc:
            print(f"完整演示数据补齐失败：{exc}")
    mode.apply_db_setting(conn)
    conn.close()
    if generated_password:
        print(f"初始管理员密码：{generated_password}（仅本次显示，请立即修改）")

    Handler.db_path = db_target
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"HAA 接口已启动: http://{args.host}:{args.port}")
    if db.is_postgres_target(db_target):
        parsed = urlparse(str(db_target))
        print(f"数据库: PostgreSQL {parsed.hostname}:{parsed.port or 5432}/{parsed.path.lstrip('/')}")
    else:
        print(f"数据库: SQLite {db_target}")
    print(f"原型:   http://{args.host}:{args.port}/")
    print(f"运行模式: {mode.label()}（HAA_MODE={mode.current()}）")
    print("演示账号: chenke / wangmin / auditor / admin，密码 demo1234")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")


if __name__ == "__main__":
    main()
