# Source Use Gate Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 让来源使用权限按用途逐项检查，未知状态默认禁止自动流程。

**Architecture:** 纯 Python 规则对象只判断某一来源对某项用途是否获准，不读取公告、不决定事实真伪。当前真实适配器仍无授权来源；规则可供以后适配器、快照库与报告生成器共用。

**Tech Stack:** Python 3 标准库、unittest。

**Spec:** `docs/superpowers/specs/2026-10-29-enterprise-risk-management-system-design.md` 第 4.1 节。

## Global Constraints

- 仅修改本项目文件，不删除目录；不提交公告原文或密钥。
- `UNKNOWN` 不能作为授权；阅读公开网页与自动获取、保存、模型传输和报告导出分别判断。
- 此规则不替代事实核验、业务复核，也不放行真实 worker。

## Review Focus

- 缺少用途权限字段时拒绝该用途。
- 拼错用途不能默许通过。
- 某一用途获准不连带授权其他用途。
- 已撤销或明确拒绝的权限保持拒绝。
- 演示来源不因元数据标记而成为真实公开来源。

---

### Task 1: 来源用途权限规则

**Files:**
- Create: `backend/app/source_rights.py`
- Test: `backend/tests/test_source_rights.py`

**Interfaces:**
- `SourceRights(source_id: str, permissions: dict[str, str])`
- `require_source_use(rights: SourceRights, use: str) -> None`，无授权时抛 `SourceUseDenied`。
- 用途固定为 `AUTOMATED_FETCH`、`RAW_RETENTION`、`MODEL_TRANSFER`、`REPORT_EXPORT`；状态固定为 `ALLOWED`、`DENIED`、`UNKNOWN`。

- [x] 写缺失、未知、拒绝、单项允许和非法用途的失败测试。
- [x] 运行单文件测试，确认因缺失规则失败。
- [x] 最小实现纯规则。
- [x] 运行单文件及全量后端测试（62 项通过）。
- [x] 更新 D0 来源矩阵和阶段状态中的规则边界。

当前规则是供未来来源适配器调用的纯函数；真实来源适配器仍保持关闭，尚未通过任何来源的接入许可。
