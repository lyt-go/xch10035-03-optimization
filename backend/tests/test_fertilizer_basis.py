"""施肥方案-检测依据关联与肥料库存场景测试。

覆盖：
- 调整前可用检测记录筛选（同树/已公布/养分不足，其他树与未公布样本排除）；
- 检测结论更正留痕与施肥调整快照固化（样本退出候选后仍可回查原结论）；
- 有限库存留料、退出/恢复资格、第二笔申领部分留料、领用前核验与核销；
- 库管留料视图与土壤检测侧用量核销回查。
"""
from __future__ import annotations

import os
import sys
import tempfile

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def fresh_client():
    fd, path = tempfile.mkstemp(suffix=".sqlite3")
    os.close(fd)
    old_db = os.environ.get("WORKBENCH_DB")
    os.environ["WORKBENCH_DB"] = path
    for mod in list(sys.modules):
        if mod.startswith("app"):
            del sys.modules[mod]

    from app.main import app
    client = TestClient(app)
    yield client

    if old_db is not None:
        os.environ["WORKBENCH_DB"] = old_db
    else:
        del os.environ["WORKBENCH_DB"]
    for suffix in (".sqlite3",):
        candidate = path[: -len(suffix)] if path.endswith(suffix) else path
    fert_db = os.path.join(os.path.dirname(path), "fertilizer.sqlite3")
    for db_path in (path, fert_db):
        try:
            os.unlink(db_path)
        except OSError:
            pass


# 种子数据：TREE-0002 的 SOIL-0002（id=2）为养分不足；TREE-0003 的 SOIL-0003（id=3）
# 同样是养分不足但属于其他树；TREE-0004 的 SOIL-0004（id=4）为已检测（未公布）。
S1_TREE = "TREE-0002"
S1_SOIL_ID = 2
OTHER_TREE_SOIL_ID = 3
UNPUBLISHED_SOIL_ID = 4
S1_PLAN_ID = 1  # FERT-0001，TREE-0002


class TestAvailableSoilTestFilter:
    def test_only_same_tree_published_insufficient_are_usable(self, fresh_client):
        # 为 S1 新增一条尚未公布结论（已检测）的样本
        created = fresh_client.post(
            "/api/soil_test",
            json={"values": {
                "检测编号": "SOIL-NEW-1", "古树编号": S1_TREE,
                "有机质含量": "2.0%", "检测人": "赵养护", "检测日期": "2026-11-01",
            }},
        ).json()
        assert created["ok"] is True
        new_id = created["entry"]["id"]

        resp = fresh_client.get(f"/api/fertilizer-basis/soil-tests?tree_code={S1_TREE}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["古树编号"] == S1_TREE
        assert data["可用数量"] >= 1
        usable_ids = [item["soil_test_id"] for item in data["可用记录"]]
        assert S1_SOIL_ID in usable_ids
        # 其他树的养分不足记录不得进入可用范围
        assert OTHER_TREE_SOIL_ID not in usable_ids
        excluded = {item["检测编号"]: item["排除原因"] for item in data["排除记录"]}
        assert any("其他古树" in reason for reason in excluded.values())
        # 同树但未公布结论的样本（已检测状态）被排除并注明原因
        unpublished = [
            item for item in data["排除记录"]
            if item["检测编号"] == "SOIL-NEW-1"
        ]
        assert unpublished and "尚未公布" in unpublished[0]["排除原因"]
        assert new_id not in usable_ids

    def test_sample_date_filter(self, fresh_client):
        resp = fresh_client.get(
            f"/api/fertilizer-basis/soil-tests?tree_code={S1_TREE}&sample_date=2026-08-15"
        )
        data = resp.json()
        assert [item["soil_test_id"] for item in data["可用记录"]] == [S1_SOIL_ID]
        # 采样日期不匹配时连排除列表都不出现（日期是显式查询条件）
        assert all(item["检测日期"] == "2026-08-15" for item in data["可用记录"])

    def test_improved_conclusion_leaves_candidate_list(self, fresh_client):
        # 结论更正为已改良后，样本退出可用范围
        fresh_client.post(f"/api/soil_test/{S1_SOIL_ID}/actions", json={"action": "改良完成"})
        data = fresh_client.get(
            f"/api/fertilizer-basis/soil-tests?tree_code={S1_TREE}"
        ).json()
        assert S1_SOIL_ID not in [item["soil_test_id"] for item in data["可用记录"]]
        excluded = next(item for item in data["排除记录"] if item["检测编号"] == "SOIL-0002")
        assert "已改良" in excluded["排除原因"]


class TestConclusionCorrectionAndSnapshot:
    def test_status_correction_is_traced(self, fresh_client):
        fresh_client.post(f"/api/soil_test/{S1_SOIL_ID}/actions", json={"action": "改良完成"})
        # 结论轨迹保留初始养分不足与更正为已改良两段，通过检测侧回查接口验证
        usage = fresh_client.get(f"/api/fertilizer-basis/soil-tests/{S1_SOIL_ID}/usage").json()
        assert usage["当前结论"] == "已改良"

        from app.fertilizer_store import fertilizer_store
        history = [
            item for item in fertilizer_store.status_history()
            if item["soil_test_id"] == S1_SOIL_ID
        ]
        after = [item for item in history if item["动作"] == "改良完成"]
        assert after and after[0]["变更前结论"] == "养分不足"
        assert after[0]["变更后结论"] == "已改良"

    def test_adjust_snapshots_conclusion_and_survives_correction(self, fresh_client):
        # 调整生效：固化当时的养分不足结论
        resp = fresh_client.post(
            f"/api/fertilizer-basis/plans/{S1_PLAN_ID}/adjust",
            json={"soil_test_id": S1_SOIL_ID, "adjust_note": "秋季追肥调整"},
        )
        assert resp.json()["ok"] is True
        snapshot = resp.json()["data"]["检测依据快照"]
        assert snapshot["采用时结论"] == "养分不足"
        assert snapshot["检测编号"] == "SOIL-0002"

        # 随后检测结论更正为已改良，样本退出候选
        fresh_client.post(f"/api/soil_test/{S1_SOIL_ID}/actions", json={"action": "改良完成"})

        # 已生效调整保留原采样结论，且仍可回查
        audit = fresh_client.get(f"/api/fertilizer-basis/plans/{S1_PLAN_ID}/audit").json()
        assert audit["存在"] is True
        stored = audit["依据快照"][0]
        assert stored["采用时结论"] == "养分不足"
        assert stored["结论是否已更正"] is True
        assert stored["样本当前结论"] == "已改良"
        assert stored["是否仍在候选列表"] is False

    def test_adjust_rejected_when_no_usable_basis(self, fresh_client):
        # 先把 S1 唯一不足样本改为已改良
        fresh_client.post(f"/api/soil_test/{S1_SOIL_ID}/actions", json={"action": "改良完成"})
        resp = fresh_client.post(
            f"/api/fertilizer-basis/plans/{S1_PLAN_ID}/adjust",
            json={"soil_test_id": S1_SOIL_ID},
        )
        body = resp.json()
        assert body["ok"] is False
        assert "已不是养分不足" in body["message"]

    def test_adjust_rejects_other_tree_sample(self, fresh_client):
        resp = fresh_client.post(
            f"/api/fertilizer-basis/plans/{S1_PLAN_ID}/adjust",
            json={"soil_test_id": OTHER_TREE_SOIL_ID},
        )
        body = resp.json()
        assert body["ok"] is False
        assert "其他古树" in body["message"]


class TestReservationAndIssuanceScenario:
    """题目主场景：12kg 库存、S1 留 8kg 未领、退出再恢复、第二笔 8kg 申领。"""

    def _apply(self, client, plan_id, quantity):
        return client.post(
            "/api/fertilizer-basis/applications",
            json={"plan_id": plan_id, "request_quantity": quantity},
        ).json()

    def test_full_reservation_withdraw_restore_and_partial_second_apply(self, fresh_client):
        client = fresh_client
        # 1. S1 施肥员选好检测依据并填写 8kg 领用量
        first = self._apply(client, S1_PLAN_ID, 8)
        assert first["ok"] is True
        app1_id = first["data"]["id"]
        assert first["data"]["预留用量"] == 8
        assert first["data"]["资格状态"] == "在候选"

        # 2. 库管确认原次用量留料（现场尚未领取）
        confirm = client.post(f"/api/fertilizer-basis/applications/{app1_id}/confirm").json()
        assert confirm["ok"] is True
        assert confirm["data"]["留料确认"] is True

        # 库管能看到这批肥料还为原申请保留多少
        inventory = client.get("/api/fertilizer-basis/inventory").json()
        batch = next(item for item in inventory if item["批次编号"] == "BATCH-0001")
        assert batch["库存总量"] == 12
        assert batch["已留料总量"] == 8
        assert batch["当前可用"] == 4

        # 3. 检测结论更正为已改良：S1 退出候选，留料不释放
        client.post(f"/api/soil_test/{S1_SOIL_ID}/actions", json={"action": "改良完成"})
        withdrawn = client.post(
            f"/api/fertilizer-basis/applications/{app1_id}/withdraw"
        ).json()
        assert withdrawn["ok"] is True
        batch = next(
            item for item in client.get("/api/fertilizer-basis/inventory").json()
            if item["批次编号"] == "BATCH-0001"
        )
        # 退出后 8kg 仍为原申请保留，可用量依旧只有 4kg
        assert batch["已留料总量"] == 8
        assert batch["当前可用"] == 4

        # 4. 另一方案申请同一批有限肥料 8kg：只能部分留料 4kg
        second = self._apply(client, S1_PLAN_ID, 8)
        assert second["ok"] is True
        app2_id = second["data"]["id"]
        assert second["data"]["申请用量"] == 8
        assert second["data"]["预留用量"] == 4
        assert "部分留料" in second["message"]

        batch = next(
            item for item in client.get("/api/fertilizer-basis/inventory").json()
            if item["批次编号"] == "BATCH-0001"
        )
        assert batch["已留料总量"] == 12
        assert batch["当前可用"] == 0

        # 5. S1 复查改回养分不足，恢复资格（自动核验到适用依据）
        client.post(f"/api/soil_test/{S1_SOIL_ID}/actions", json={"action": "标记不足"})
        restored = client.post(
            f"/api/fertilizer-basis/applications/{app1_id}/restore"
        ).json()
        assert restored["ok"] is True
        assert restored["data"]["资格状态"] == "在候选"
        assert restored["data"]["soil_test_id"] == S1_SOIL_ID

        # 6. 实际领用前核验：原申请仍可走原用量 8kg
        issue1 = client.post(
            f"/api/fertilizer-basis/applications/{app1_id}/issue", json={}
        ).json()
        assert issue1["ok"] is True
        assert issue1["data"]["已核销量"] == 8
        assert issue1["data"]["资格状态"] == "已核销"
        assert "SOIL-0002" in issue1["message"]

        # 第二笔申请能领的就是它留到的 4kg
        issue2 = client.post(
            f"/api/fertilizer-basis/applications/{app2_id}/issue", json={}
        ).json()
        assert issue2["ok"] is True
        assert issue2["data"]["已核销量"] == 4

        inventory = client.get("/api/fertilizer-basis/inventory").json()
        batch = next(item for item in inventory if item["批次编号"] == "BATCH-0001")
        assert batch["已核销出库"] == 12
        assert batch["当前可用"] == 0

        # 土壤检测侧可查用量是否已核销
        usage = client.get(f"/api/fertilizer-basis/soil-tests/{S1_SOIL_ID}/usage").json()
        assert usage["累计核销量"] == 12
        assert len(usage["引用记录"]) == 2

    def test_issue_blocked_while_withdrawn_and_basis_invalid(self, fresh_client):
        client = fresh_client
        first = self._apply(client, S1_PLAN_ID, 8)
        app1_id = first["data"]["id"]
        client.post(f"/api/fertilizer-basis/applications/{app1_id}/confirm")

        # 结论更正 + 退出候选期间禁止领用
        client.post(f"/api/soil_test/{S1_SOIL_ID}/actions", json={"action": "改良完成"})
        client.post(f"/api/fertilizer-basis/applications/{app1_id}/withdraw")
        blocked = client.post(
            f"/api/fertilizer-basis/applications/{app1_id}/issue", json={}
        ).json()
        assert blocked["ok"] is False
        assert "退出候选" in blocked["message"]

        # 恢复资格时因依据已不是养分不足而失败
        restore_fail = client.post(
            f"/api/fertilizer-basis/applications/{app1_id}/restore"
        ).json()
        assert restore_fail["ok"] is False
        assert "没有可用的养分不足检测依据" in restore_fail["message"]

        # 复查改回不足后恢复成功，再领用即通过核验
        client.post(f"/api/soil_test/{S1_SOIL_ID}/actions", json={"action": "标记不足"})
        assert client.post(
            f"/api/fertilizer-basis/applications/{app1_id}/restore"
        ).json()["ok"] is True
        issue = client.post(
            f"/api/fertilizer-basis/applications/{app1_id}/issue", json={}
        ).json()
        assert issue["ok"] is True
        assert issue["data"]["已核销量"] == 8

    def test_issue_cannot_exceed_reserved_quantity(self, fresh_client):
        client = fresh_client
        first = self._apply(client, S1_PLAN_ID, 8)
        app1_id = first["data"]["id"]
        over = client.post(
            f"/api/fertilizer-basis/applications/{app1_id}/issue",
            json={"quantity": 9},
        ).json()
        assert over["ok"] is False
        assert "超过该申请剩余预留" in over["message"]

    def test_second_application_cannot_take_reserved_stock(self, fresh_client):
        client = fresh_client
        self._apply(client, S1_PLAN_ID, 8)
        # 库存仅剩 4kg，再申请 8kg 只能留 4kg；第三笔申请无料可留
        second = self._apply(client, S1_PLAN_ID, 8)
        assert second["data"]["预留用量"] == 4
        third = self._apply(client, S1_PLAN_ID, 8)
        assert third["ok"] is False
        assert "无可用库存" in third["message"]
