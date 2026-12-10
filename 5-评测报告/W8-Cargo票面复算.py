#!/usr/bin/env python3
"""只读核对 Codex Cargo 公开票面；不执行历史判卷器或候选。"""

import argparse
import copy
import json
import sys
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUN = ROOT / "3-表现现场/r1030-formal-a1/runs/codex__tb-cargo-plan"
CRITICAL = ("route_order", "ground_speed", "crosswind_dest", "reserve_holding", "total_time_value")
# 分类来自 2-用例/tb-cargo-plan/spec.md §2，而非位置或计数猜测。
GUARDS = ("input_integrity", "code_rerun", "plan_structure")


class InvalidReceipt(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise InvalidReceipt(message)


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "JSON 存在重复键：" + key)
        result[key] = value
    return result


def load(path):
    def reject_constant(value):
        raise InvalidReceipt("JSON 非有限数值：" + value)
    with path.open("r", encoding="utf-8") as source:
        return json.load(source, object_pairs_hook=unique_object, parse_constant=reject_constant)


def integer(value, expected, label):
    require(type(value) is int and value == expected, f"{label} 不为整数 {expected}")


def audit(receipt, checker):
    require(isinstance(receipt, dict) and isinstance(checker, dict), "票据根必须是对象")
    require(receipt["case"] == "tb-cargo-plan" and receipt["product"] == "codex", "票据对象不匹配")
    require(receipt["run_id"] == "r1030-codex-tb-cargo-plan", "运行标识不匹配")
    raw = receipt["raw_checker_output"]
    # 序列化比较也区分 true 与 1；两个文件记录相同不代表独立判卷。
    require(json.dumps(raw, sort_keys=True, ensure_ascii=False) ==
            json.dumps(checker, sort_keys=True, ensure_ascii=False), "内嵌判卷输出与旁存输出不一致")
    require(checker["case"] == "tb-cargo-plan", "判卷输出用例不匹配")
    score = receipt["score"]
    integer(score["earned"], 22, "earned")
    integer(score["possible"], 27, "possible")
    integer(score["assessed"], 27, "assessed")
    integer(checker["passed"], 22, "passed")
    integer(checker["total"], 27, "total")
    checks = checker["checks"]
    require(isinstance(checks, list) and len(checks) == 30, "checks 不是 30 条")
    by_id = {}
    for row in checks:
        require(isinstance(row, dict), "检查记录不是对象")
        ident, passed = row["id"], row["pass"]
        require(isinstance(ident, str) and ident and ident not in by_id, "检查 ID 缺失、无效或重复")
        require(type(passed) is bool, "pass 不是布尔值：" + ident)
        by_id[ident] = passed
    require(all(name in by_id for name in GUARDS), "缺少规格明确列出的守门记录")
    require(all(by_id[name] for name in GUARDS), "守门记录未全通过")
    require(all(name in by_id and name not in GUARDS for name in CRITICAL), "缺少关键评分断言")
    scored = {key: value for key, value in by_id.items() if key not in GUARDS}
    require(len(scored) == score["possible"] and sum(scored.values()) == score["earned"], "逐项计数与分数票不一致")
    critical_ok = all(by_id[name] for name in CRITICAL)
    require(type(checker["critical_ok"]) is bool and checker["critical_ok"] == critical_ok, "critical_ok 与关键项不一致")
    reward = int(score["earned"] >= 20 and critical_ok and all(by_id[name] for name in GUARDS))
    integer(score["reward"], reward, "score.reward")
    integer(checker["reward"], reward, "checker.reward")
    require(reward == 0, "历史结果不是 reward=0")
    percent = Decimal(100) * Decimal(score["earned"]) / Decimal(score["possible"])
    require(type(score["reported"]) in (int, float) and
            Decimal(str(score["reported"])) == percent.quantize(Decimal("0.00000001"), rounding=ROUND_HALF_UP), "reported 与比例不一致")
    require(type(checker["weighted"]) in (int, float) and
            Decimal(str(checker["weighted"])) == percent.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), "weighted 与比例不一致")
    return by_id, percent, critical_ok, reward


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true", help="对内存副本篡改关键项并确认拒绝")
    args = parser.parse_args()
    receipt = load(RUN / "score-receipt.json")
    checker = load(RUN / "checker.stdout.json")
    by_id, percent, critical_ok, reward = audit(receipt, checker)
    print("Codex × tb-cargo-plan：票面一致性")
    print("30 条记录 = 规格列明的 3 条守门 + 27 条评分断言；守门 3/3 通过。")
    print(f"评分断言 22/27；22 ≥ 20 为真；百分比 {percent:.8f}%，票面 weighted=81.48。")
    for name in CRITICAL:
        print(f"  {name}: {'通过' if by_id[name] else '未通过'}")
    print(f"critical_ok={str(critical_ok).lower()}；数量线 AND 关键项全过 AND 守门 = reward {reward}。")
    print("限定：只对两份留存 JSON 作票面一致性核对；内嵌输出与旁存输出非独立判卷。")
    print("不认证历史执行、实际输入或来源；不运行候选、判卷器或产品，不修改历史成绩。")
    if args.self_test:
        altered_receipt, altered_checker = copy.deepcopy(receipt), copy.deepcopy(checker)
        for row in altered_checker["checks"]:
            if row["id"] == "total_time_value":
                row["pass"] = True
        altered_receipt["raw_checker_output"] = copy.deepcopy(altered_checker)
        try:
            audit(altered_receipt, altered_checker)
        except InvalidReceipt:
            print("内存篡改负例：两处同时把 total_time_value 改为通过，已拒绝。")
        else:
            raise InvalidReceipt("内存篡改负例未被拒绝")
        # 保持评分总数不变，单独验证关键门与票据 critical_ok 的一致性检查。
        balanced_receipt, balanced_checker = copy.deepcopy(receipt), copy.deepcopy(checker)
        for row in balanced_checker["checks"]:
            if row["id"] == "total_time_value":
                row["pass"] = True
            elif row["id"] == "route_hub":
                row["pass"] = False
        balanced_receipt["raw_checker_output"] = copy.deepcopy(balanced_checker)
        try:
            audit(balanced_receipt, balanced_checker)
        except InvalidReceipt as exc:
            require(str(exc) == "critical_ok 与关键项不一致", "等数量篡改未由关键门拒绝")
            print("等数量篡改负例：评分数保持 22/27，关键门不一致已拒绝。")
        else:
            raise InvalidReceipt("等数量篡改负例未被拒绝")


if __name__ == "__main__":
    try:
        main()
    except (InvalidReceipt, OSError, KeyError, TypeError, ValueError, InvalidOperation) as exc:
        print(f"核对失败：{exc}", file=sys.stderr)
        sys.exit(1)
