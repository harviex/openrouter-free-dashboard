#!/usr/bin/env python3
"""Build the merged daily free-model report from OpenRouter + OpenCode data.

Outputs (stdout):
  1. Combined usage Top5 (both sources, normalized to absolute tokens, source-tagged)
  2. Update status per source: NOCHANGE / CHANGED total=.. +.. -.. ~.. with name lists

Before snapshots are read from /tmp set by the wrapper shell script.
"""
import json
import os
import re
import sys

REPO = os.path.dirname(os.path.abspath(__file__))
OR_AFTER = os.path.join(REPO, "data", "models.json")
OC_AFTER = os.path.join(REPO, "data", "opencode_models.json")
OR_BEFORE = "/tmp/or_models_before.json"
OC_BEFORE = "/tmp/oc_models_before.json"


def load(p):
    try:
        with open(p) as f:
            return json.load(f)
    except Exception:
        return {}


def or_model_key(m):
    return (
        m.get("id", ""), m.get("usage_volume", ""), m.get("parameters", ""),
        m.get("score", ""), m.get("context_length", 0),
        m.get("has_tools", False), m.get("has_vision", False),
        m.get("has_reasoning", False), m.get("provider", ""),
    )


def oc_model_key(m):
    return (
        m.get("id", ""), m.get("usage_volume", ""), m.get("context_length", 0),
        m.get("family", ""), m.get("release_date", ""),
    )


def dict_of(data, keyfn):
    return {m.get("id", ""): keyfn(m) for m in data.get("models", []) if "id" in m}


def change_block(label, before_p, after_p, keyfn):
    before = dict_of(load(before_p), keyfn)
    after = dict_of(load(after_p), keyfn)
    added = sorted(set(after) - set(before))
    removed = sorted(set(before) - set(after))
    changed = sorted(k for k in set(before) & set(after) if before[k] != after[k])
    total = len(after)
    if not (added or removed or changed):
        lines = ["【%s】更新：NOCHANGE（%d 个可用免费模型）" % (label, total)]
        return lines, False
    lines = ["【%s】更新：CHANGED total=%d +%d -%d ~%d" %
             (label, total, len(added), len(removed), len(changed))]
    if added:
        lines.append("  🆕 新增: " + ", ".join(added))
    if removed:
        lines.append("  ⛔ 移除: " + ", ".join(removed))
    if changed:
        lines.append("  🔄 变更: " + ", ".join(changed))
    return lines, True


def or_tokens(m):
    """OpenRouter usage_raw is in billions of tokens."""
    v = m.get("usage_raw")
    if isinstance(v, (int, float)):
        return float(v) * 1e9
    s = str(m.get("usage_volume", "")).replace(",", "")
    mt = re.search(r"([\d.]+)\s*([TBMK]?)", s, re.I)
    if not mt:
        return 0.0
    mult = {"T": 1e12, "B": 1e9, "M": 1e6, "K": 1e3, "": 1e9}.get(mt.group(2).upper(), 1e9)
    return float(mt.group(1)) * mult


def oc_tokens(m):
    return float(m.get("usage_raw") or 0)


def fmt(tok):
    if tok >= 1e12:
        return "%.1fT" % (tok / 1e12)
    if tok >= 1e9:
        return "%.1fB" % (tok / 1e9)
    if tok >= 1e6:
        return "%.1fM" % (tok / 1e6)
    return "%.0f" % tok


def main():
    or_data = load(OR_AFTER)
    oc_data = load(OC_AFTER)

    # Combined usage Top5
    entries = []
    for m in or_data.get("models", []):
        entries.append(("OpenRouter", m.get("id", ""), or_tokens(m), m.get("usage_volume", "")))
    for m in oc_data.get("models", []):
        entries.append(("OpenCode", m.get("id", ""), oc_tokens(m), m.get("usage_volume", "")))
    entries.sort(key=lambda x: -x[2])

    print("每日免费模型报告 · %s" % (oc_data.get("last_updated") or or_data.get("last_updated") or ""))
    print("=" * 46)
    print("🔥 使用量 Top5（OpenRouter + OpenCode 合并）:")
    for i, (src, mid, tok, vol) in enumerate(entries[:5], 1):
        print("  %d. [%s] %s — %s" % (i, src, mid, fmt(tok)))
    print()

    oc_lines, oc_changed = change_block("OpenCode", OC_BEFORE, OC_AFTER, oc_model_key)
    or_lines, or_changed = change_block("OpenRouter", OR_BEFORE, OR_AFTER, or_model_key)
    for ln in oc_lines + or_lines:
        print(ln)

    # Signal to shell whether any source changed (for commit decision)
    # Printed as a machine-readable last line.
    print("__CHANGED__=%s" % ("1" if (oc_changed or or_changed) else "0"))


if __name__ == "__main__":
    main()
