"""Short bilingual messages for reason codes. Register details stay in English."""

from __future__ import annotations

MESSAGES: dict[str, dict[str, str]] = {
    "evidence_number": {
        "en": "Draft introduced a number that is not in the source.",
        "zh": "草稿出现了原文中没有的数字。",
    },
    "evidence_benefit": {
        "en": "Draft introduced a benefit that is not in the source.",
        "zh": "草稿出现了原文中没有的权益。",
    },
    "evidence_truncated": {
        "en": "Draft dropped too much of the source text.",
        "zh": "草稿删掉了过多原文。",
    },
    "model_empty": {
        "en": "Model returned an empty field.",
        "zh": "模型把该字段返回成了空文本。",
    },
    "model_invalid": {
        "en": "Model output was not a JSON object of strings.",
        "zh": "模型输出不是字符串字段组成的 JSON 对象。",
    },
    "refund_conflict": {
        "en": "Cancellation copy states both a hard no-refund and a hard full refund.",
        "zh": "退改文案同时出现无条件不可退和无条件全额可退。",
    },
    "cancel_review": {
        "en": "Cancellation copy mixes conditional refund and no-refund language.",
        "zh": "退改文案同时包含有条件可退和有条件不可退，需要人工看一眼。",
    },
    "cancel_marker_lost": {
        "en": "Draft dropped a cancellation condition that the source stated.",
        "zh": "草稿丢失了原文中的退改条件。",
    },
    "reseller_claim": {
        "en": "Copy still names a reseller or private booking channel.",
        "zh": "文案仍包含转售渠道或私有预订入口的自称。",
    },
    "venue_mismatch": {
        "en": "Title pins one venue zone while the body names another.",
        "zh": "标题限定了其中一个场地分区，正文却写了另一个分区。",
    },
    "register_only": {
        "en": "Field is recorded for review and is not written.",
        "zh": "该字段只登记、不写回。",
    },
    "unsupported_field": {
        "en": "Field is outside this rule pack and was not written.",
        "zh": "该字段不在规则包的写入范围内，未写回。",
    },
    "stale_snapshot": {
        "en": "Target changed after the draft snapshot; write skipped.",
        "zh": "草稿快照之后目标已变化，已跳过写入。",
    },
    "idempotent_skip": {
        "en": "This exact field value was already written.",
        "zh": "该字段的这一内容已经写过，已跳过。",
    },
    "write_failed": {
        "en": "Write failed before the target changed.",
        "zh": "写入失败，目标内容未被改成新稿。",
    },
    "write_uncertain": {
        "en": "Write result was uncertain; the target was left untouched by recovery.",
        "zh": "写入结果不确定，恢复逻辑没有覆盖目标。",
    },
    "restore_conflict": {
        "en": "Restore skipped a field because someone else changed it.",
        "zh": "该字段已被其他人改成第三种值，恢复时已跳过。",
    },
    "readback_mismatch": {
        "en": "Readback did not match the write; restore was attempted.",
        "zh": "回读与写入不一致，已尝试恢复。",
    },
    "not_approved": {
        "en": "Write was requested before a human approved the proposal.",
        "zh": "提案尚未批准，已拒绝写入。",
    },
    "draft_changed": {
        "en": "Draft changed after approval; write skipped.",
        "zh": "批准之后草稿变了，已跳过写入。",
    },
    "nothing_to_write": {
        "en": "No writable changes remain.",
        "zh": "没有需要写回的变更。",
    },
    "waiting_for_human": {
        "en": "Proposal is waiting for a human.",
        "zh": "提案正在等待人工审核。",
    },
    "exception": {
        "en": "The item failed and the rest of the run continued.",
        "zh": "该条目失败，同一批次的其他条目继续处理。",
    },
    "dry_run": {
        "en": "Write is disabled; the plan was saved and nothing was sent.",
        "zh": "未开启写入，只保存了计划，没有发出写操作。",
    },
}

SUGGESTIONS: dict[str, str] = {
    "evidence_number": "Edit the draft so every number already appears in the source.",
    "evidence_benefit": "Remove the new benefit or add it to the source before drafting again.",
    "evidence_truncated": "Keep the factual sentences from the source.",
    "model_empty": "Re-run the draft or fill the field manually.",
    "model_invalid": "Re-run the draft. The model must return JSON.",
    "refund_conflict": "Ask a person to pick one cancellation policy before publishing.",
    "cancel_review": "Have a person confirm the conditional cancellation wording.",
    "cancel_marker_lost": "Put the missing condition back into the draft.",
    "reseller_claim": "Remove reseller and private-channel wording.",
    "venue_mismatch": "Align the title and the body to the same venue zone.",
    "register_only": "Keep this field in the review queue. Do not publish it.",
    "unsupported_field": "Drop the field or add it to a pack if it should be in scope.",
    "stale_snapshot": "Refresh the snapshot, draft again, and review the new proposal.",
    "idempotent_skip": "No action. The same value is already on the target.",
    "write_failed": "Inspect the target adapter error and run the write stage again.",
    "write_uncertain": "Compare the live record with the proposal before trying again.",
    "restore_conflict": "Leave the third-party edit in place and review it manually.",
    "readback_mismatch": "Inspect the live record. Restore runs only on values this run wrote.",
    "not_approved": "Approve the proposal, then run the write stage.",
    "draft_changed": "Approve the current proposal. Do not write an unapproved edit.",
    "nothing_to_write": "No action.",
    "waiting_for_human": "Review the proposal and approve it.",
    "exception": "Read the item event and fix the adapter or the record.",
    "dry_run": "Pass --write after approval when you intend to publish.",
}


def text(code: str, language: str = "en") -> str:
    """Return the localized short message for ``code``."""
    row = MESSAGES.get(code)
    if row is None:
        return code
    if language == "zh" and row.get("zh"):
        return row["zh"]
    return row.get("en", code)


def suggestion(code: str) -> str:
    """Return the English next step stored in the register."""
    return SUGGESTIONS.get(code, "Review this item.")
