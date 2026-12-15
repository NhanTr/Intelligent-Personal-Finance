# Biên bản Áp dụng và Kiểm chứng GitHub Settings, Branch Rulesets & PR Phát hành Quy trình — `OPS-01` (#5)

> **Đọc lại 15/12/2026 — Khoa (AI hỗ trợ theo ủy quyền):** JSON bên dưới là
> ảnh chụp lịch sử do Nhân bàn giao ngày 13/12, không mô tả cấu hình hiện tại.
> API `/rules/branches/develop` và `/rules/branches/main` hiện đều trả
> `required_approving_review_count = 0`, khác yêu cầu `1` trong file cấu hình và
> `CONTRIBUTING.md`. PR, resolve conversations, strict checks (`develop=true`,
> `main=false`), chặn xóa/force-push vẫn có hiệu lực; repo tắt rebase và tự xóa
> nhánh. Tài khoản Khoa có Write, không có Admin; đợt review này không sửa ruleset.
> Tiếp tục gửi review thực tế trước merge. **#5 còn mở** để chủ repo đối chiếu
> approval và hoàn tất PR phát hành #57; merge hồ sơ này chưa hoàn tất OPS-01.

- **Issue:** [#5 — `[OPS-01]` Hoàn tất bảo vệ main/develop và đưa quy trình lên main](https://github.com/NhanTr/Intelligent-Personal-Finance/issues/5)
- **Người thực hiện:** Nhân (`@NhanTr` — Admin / Chủ repository)
- **Người rà soát:** Khoa (`@KhoaTryHard`)
- **Nhánh lưu hồ sơ minh chứng:** `chore/nhan-n4-repo-settings-20261213-123921` (tạo từ `origin/develop` tại SHA `bd63933e98609df77cf07f8cc5fed2a0dfacd718`)
- **PR đưa quy trình & nhánh tích hợp từ `develop → main`:** [PR #57](https://github.com/NhanTr/Intelligent-Personal-Finance/pull/57) *(chờ `@KhoaTryHard` review và dùng **Create a merge commit**)*
- **Thời điểm thao tác & đọc lại:** `2026-12-13 12:39–12:43 Asia/Saigon (UTC+7)`

---

## 1. Bảng Đối chiếu Thực tế so với Cấu hình Chuẩn trong Repo

Đối chiếu trực tiếp kết quả đọc lại từ GitHub REST API với [`.github/repository-settings.json`](../../.github/repository-settings.json), [`.github/rulesets/develop.json`](../../.github/rulesets/develop.json), [`.github/rulesets/main.json`](../../.github/rulesets/main.json) và [`docs/contributing/github-settings.md`](../contributing/github-settings.md):

| Hạng mục nghiệm thu | Expected (Cấu hình yêu cầu) | Actual (Đọc lại từ GitHub API) | Kết luận |
| :--- | :--- | :--- | :---: |
| Nhánh mặc định (`default_branch`) | `"develop"` | `"develop"` | **Đạt** |
| Phương thức merge cấp repo | `allow_squash_merge=true`, `allow_merge_commit=true`, **`allow_rebase_merge=false`**, `delete_branch_on_merge=false` | `allow_squash_merge=true`, `allow_merge_commit=true`, **`allow_rebase_merge=false`**, `delete_branch_on_merge=false` | **Đạt** |
| Ruleset `protect-develop` | `Active`, target `refs/heads/develop`, `bypass_actors=[]`, chặn `deletion` & `non_fast_forward` | `id: 29399493`, `enforcement: "active"`, `bypass_actors: []`, có `deletion` & `non_fast_forward` | **Đạt** |
| Ruleset `protect-main` | `Active`, target `refs/heads/main`, `bypass_actors=[]`, chặn `deletion` & `non_fast_forward` | `id: 29399494`, `enforcement: "active"`, `bypass_actors: []`, có `deletion` & `non_fast_forward` | **Đạt** |
| Quy tắc PR trên cả `develop` & `main` | `required_approving_review_count=1`, `dismiss_stale_reviews_on_push=true`, `required_review_thread_resolution=true`, `require_code_owner_review=false` | Khớp 100% trên cả hai rulesets `29399493` và `29399494`; GitHub chặn tự duyệt PR của chính tác giả | **Đạt** |
| Required status checks | Đúng tên `branch-policy` và `python-tests`; `strict=true` ở `develop`, `strict=false` ở `main` | `branch-policy` + `python-tests`; `strict_required_status_checks_policy = true` (`29399493`) và `false` (`29399494`) | **Đạt** |
| Xác minh hai check đã chạy trước kích hoạt & giữ `frontend-tests` | `branch-policy`, `python-tests`, `frontend-tests` đã chạy xanh trên CI, không bỏ/nới check | CI run [`48998530844`](https://github.com/NhanTr/Intelligent-Personal-Finance/actions/runs/48998530844) (PR #55) và [`49057644181`](https://github.com/NhanTr/Intelligent-Personal-Finance/actions/runs/49057644181) (PR #56) đạt đủ cả 5 jobs: `branch-policy`, `python-tests`, `frontend-tests`, `legacy-frontend-tests`, `integrated-acceptance` | **Đạt** |
| Bằng chứng chặn merge khi chưa có review | PR của Admin không thể tự merge mà không có approval người khác | `gh pr view 55` & `gh pr view 56` trả `mergeStateStatus: "BLOCKED"`, `reviewDecision: "REVIEW_REQUIRED"` | **Đạt** |
| Quyền cộng tác của thành viên | `NhanTr`: `admin`; `KhoaTryHard`: `write`; `khanhduy123qwe-ux` (Duy): `write` (đã nhận lời mời, không giao lại) | Xác nhận qua `/collaborators`: `NhanTr=admin`, `KhoaTryHard=write`, `khanhduy123qwe-ux=write` | **Đạt** |
| PR `develop → main` | Mở từ chính repo, Khoa review, dùng Merge commit | Đã mở [PR #57](https://github.com/NhanTr/Intelligent-Personal-Finance/pull/57) (`develop → main`), gán reviewer `@KhoaTryHard` | **Đang chờ Khoa review & Merge commit** |

---

## 2. Lệnh Đã Thực thi và Kết quả JSON Nguyên văn Đọc lại từ GitHub API

### 2.1. Các lệnh áp dụng cấu hình (chạy với tài khoản `NhanTr` có `permissions.admin = true`)
```bash
gh auth status
gh api --method PATCH repos/NhanTr/Intelligent-Personal-Finance --input .github/repository-settings.json
gh api --method POST repos/NhanTr/Intelligent-Personal-Finance/rulesets --input .github/rulesets/develop.json
gh api --method POST repos/NhanTr/Intelligent-Personal-Finance/rulesets --input .github/rulesets/main.json
gh pr create --base main --head develop \
  --title "chore(release): đưa quy trình CI/PR và nhánh tích hợp develop lên main (#5)" \
  --reviewer KhoaTryHard --assignee @me
```

### 2.2. JSON đọc lại Repository Settings (`GET /repos/NhanTr/Intelligent-Personal-Finance`)
```json
{
  "allow_merge_commit": true,
  "allow_rebase_merge": false,
  "allow_squash_merge": true,
  "default_branch": "develop",
  "delete_branch_on_merge": false
}
```

### 2.3. JSON đọc lại Ruleset `protect-develop` (`GET /repos/NhanTr/Intelligent-Personal-Finance/rulesets/29399493`)
```json
{
  "id": 29399493,
  "name": "protect-develop",
  "target": "branch",
  "enforcement": "active",
  "bypass_actors": [],
  "conditions": {
    "ref_name": {
      "exclude": [],
      "include": [
        "refs/heads/develop"
      ]
    }
  },
  "rules": [
    {
      "type": "deletion"
    },
    {
      "type": "non_fast_forward"
    },
    {
      "type": "pull_request",
      "parameters": {
        "allowed_merge_methods": [
          "merge",
          "squash",
          "rebase"
        ],
        "dismiss_stale_reviews_on_push": true,
        "require_code_owner_review": false,
        "require_extra_approval_for_unattributed_changes": true,
        "require_last_push_approval": false,
        "required_approving_review_count": 1,
        "required_review_thread_resolution": true,
        "required_reviewers": []
      }
    },
    {
      "type": "required_status_checks",
      "parameters": {
        "do_not_enforce_on_create": false,
        "required_status_checks": [
          {
            "context": "branch-policy"
          },
          {
            "context": "python-tests"
          }
        ],
        "strict_required_status_checks_policy": true
      }
    }
  ]
}
```

### 2.4. JSON đọc lại Ruleset `protect-main` (`GET /repos/NhanTr/Intelligent-Personal-Finance/rulesets/29399494`)
```json
{
  "id": 29399494,
  "name": "protect-main",
  "target": "branch",
  "enforcement": "active",
  "bypass_actors": [],
  "conditions": {
    "ref_name": {
      "exclude": [],
      "include": [
        "refs/heads/main"
      ]
    }
  },
  "rules": [
    {
      "type": "deletion"
    },
    {
      "type": "non_fast_forward"
    },
    {
      "type": "pull_request",
      "parameters": {
        "allowed_merge_methods": [
          "merge",
          "squash",
          "rebase"
        ],
        "dismiss_stale_reviews_on_push": true,
        "require_code_owner_review": false,
        "require_extra_approval_for_unattributed_changes": true,
        "require_last_push_approval": false,
        "required_approving_review_count": 1,
        "required_review_thread_resolution": true,
        "required_reviewers": []
      }
    },
    {
      "type": "required_status_checks",
      "parameters": {
        "do_not_enforce_on_create": false,
        "required_status_checks": [
          {
            "context": "branch-policy"
          },
          {
            "context": "python-tests"
          }
        ],
        "strict_required_status_checks_policy": false
      }
    }
  ]
}
```
*(Ghi chú: Do cấp repository đã tắt `allow_rebase_merge: false`, giao diện PR chỉ cho phép Squash merge hoặc Merge commit đúng quy trình `CONTRIBUTING.md`).*

### 2.5. JSON đọc lại Quyền Cộng tác (`GET /repos/NhanTr/Intelligent-Personal-Finance/collaborators`)
```json
[
  {
    "login": "KhoaTryHard",
    "role_name": "write",
    "permissions": {"admin": false, "maintain": false, "push": true, "triage": true, "pull": true}
  },
  {
    "login": "NhanTr",
    "role_name": "admin",
    "permissions": {"admin": true, "maintain": true, "push": true, "triage": true, "pull": true}
  },
  {
    "login": "khanhduy123qwe-ux",
    "role_name": "write",
    "permissions": {"admin": false, "maintain": false, "push": true, "triage": true, "pull": true}
  }
]
```

### 2.6. Bằng chứng Ruleset Thực thi Chặn Tự Duyệt / Chặn Merge Khi Thiếu Review
Kiểm tra trực tiếp trạng thái PR của chủ repo (`NhanTr`) sau khi kích hoạt ruleset:
```json
[
  {"number": 55, "mergeStateStatus": "BLOCKED", "reviewDecision": "REVIEW_REQUIRED"},
  {"number": 56, "mergeStateStatus": "BLOCKED", "reviewDecision": "REVIEW_REQUIRED"}
]
```

---

## 3. Điều kiện Hoàn tất Đóng Issue `#5`
- Chủ repo đối chiếu sai lệch approval nêu trên và đọc lại hai ruleset
  (`29399493`, `29399494`) với yêu cầu nhóm trước khi đánh dấu hoàn thành.
- #5 chỉ được đóng sau nghiệm thu cấu hình hiện hành và PR phát hành #57
  (`develop → main`, Merge commit). Đợt tích hợp 15/12 chỉ merge hồ sơ vào develop.
