#!/usr/bin/env bash
# 云端任务启动门禁：确认工作区干净、位于主分支，并快进到 origin/main 最新提交。
# 只做同步，不处理认证；认证由 WorkBuddy 运行环境/凭据助手提供给 git，禁止把 Token 写进 remote URL。
set -euo pipefail

REMOTE="${WXREPO_REMOTE:-origin}"
BRANCH="${WXREPO_BRANCH:-main}"

fail() {
  echo "cloud_sync: $*" >&2
  exit 1
}

if ! git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  fail "当前目录不是 Git 仓库；请先由 WorkBuddy 工作区/用户克隆仓库（勿把 Token 写进 URL）"
fi

if ! git remote get-url "$REMOTE" >/dev/null 2>&1; then
  fail "缺少远程 $REMOTE"
fi

if [ -n "$(git status --porcelain)" ]; then
  fail "工作区存在未提交改动，拒绝同步；请丢弃或提交后再启动云端任务，避免在旧内容上继续操作"
fi

if ! git fetch --prune "$REMOTE" >/dev/null; then
  fail "git fetch $REMOTE 失败；检查网络与仓库读取权限，禁止在未同步状态下继续"
fi

if current_branch="$(git symbolic-ref --quiet --short HEAD 2>/dev/null)"; then
  if [ "$current_branch" != "$BRANCH" ]; then
    fail "当前分支为 ${current_branch}，云端任务必须从 ${BRANCH} 出发"
  fi
else
  # 空沙盒 / CI 可能是 detached HEAD：优先切回已有本地分支，没有则从远程分支创建，避免覆盖本地提交
  if git show-ref --verify --quiet "refs/heads/$BRANCH"; then
    if ! git checkout "$BRANCH" >/dev/null 2>&1; then
      fail "无法切换到已有本地分支 $BRANCH"
    fi
  else
    if ! git checkout -b "$BRANCH" "$REMOTE/$BRANCH" >/dev/null 2>&1; then
      fail "无法从 $REMOTE/$BRANCH 创建本地分支 $BRANCH"
    fi
  fi
fi

if ! git merge --ff-only "$REMOTE/$BRANCH" >/dev/null; then
  fail "本地 ${BRANCH} 无法快进到 ${REMOTE}/${BRANCH}（可能已分叉或领先）；请重新克隆或人工处理"
fi

head_sha="$(git rev-parse HEAD)"
remote_sha="$(git rev-parse "$REMOTE/$BRANCH")"
if [ "$head_sha" != "$remote_sha" ]; then
  fail "同步后 HEAD($head_sha) 与 $REMOTE/$BRANCH($remote_sha) 不一致；可能存在未推送的本地提交"
fi

echo "cloud_sync: 已同步 $REMOTE/$BRANCH @ $head_sha"
