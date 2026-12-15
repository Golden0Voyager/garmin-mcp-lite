# AGENTS.md

## 发布（tag 驱动）

- 发版流程以 `/Users/hainingyu/Code/docs/infra/github-actions/release-pipeline-standard.md` 为准（2026-12-15 更新，含 v0.1.15 实战记录、恢复决策树与发布前后自检清单）。动手前先读它的 §7 和 §8。
- 唯一发布入口是 `.github/workflows/release.yml`（`on: push: tags: ["v*"]`）：build → smoke → PyPI(OIDC) → Registry → Release → verify。不要手工 `uv publish`，也不要新增第二个 tag 触发器。
- 打 tag 是不可逆动作：PyPI 上传后只能 yank + 发补丁版本。先过自检清单，再 `git tag -a vX.Y.Z && git push origin vX.Y.Z`。
- tag 一致性闸门要求 `pyproject.toml`、`server.json`（含 `packages[].version`）与 tag 三者相同；`uv.lock` 里的项目版本也要一并刷新。
- `server.json` 的 `description` 上限 100 字符（Registry schema），并保持 `$schema` 校验通过。
