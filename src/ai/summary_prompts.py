"""Optional, additive summary preferences from the SUMMARY_PROMPTS secret."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

# Keep configuration comfortably below the Actions secret size limit, and
# bound the supplemental input on each LLM request. Count UTF-8 bytes so
# non-ASCII preferences get the same limit in both Python and the browser.
MAX_CONFIG_BYTES = 45000
MAX_PROMPT_BYTES = 12000


def _prompt(value: object, field_name: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"SUMMARY_PROMPTS: {field_name} must be a string")
    cleaned = value.strip()
    if len(cleaned.encode("utf-8")) > MAX_PROMPT_BYTES:
        raise ValueError(f"SUMMARY_PROMPTS: {field_name} exceeds {MAX_PROMPT_BYTES} UTF-8 bytes")
    return cleaned


@dataclass(frozen=True)
class SummaryPrompts:
    global_prompt: str = ""
    courses: dict[str, str] = field(default_factory=dict)

    @classmethod
    def parse(cls, raw: str) -> SummaryPrompts:
        """Parse once at startup; never include secret contents in errors."""
        if not raw.strip():
            return cls()
        if len(raw.encode("utf-8")) > MAX_CONFIG_BYTES:
            raise ValueError(f"SUMMARY_PROMPTS exceeds {MAX_CONFIG_BYTES} UTF-8 bytes")
        try:
            data = json.loads(raw)
        except ValueError:
            raise ValueError("SUMMARY_PROMPTS must be valid JSON") from None
        if not isinstance(data, dict) or set(data) - {"global", "courses"}:
            raise ValueError("SUMMARY_PROMPTS must be an object with global and/or courses")
        global_prompt = _prompt(data.get("global", ""), "global")
        courses = data.get("courses", {})
        if not isinstance(courses, dict):
            raise ValueError("SUMMARY_PROMPTS: courses must be an object")
        validated = {}
        for course_id, prompt in courses.items():
            if not re.fullmatch(r"[0-9]+", course_id):
                raise ValueError("SUMMARY_PROMPTS: course IDs must contain only digits")
            validated[course_id] = _prompt(prompt, "course prompt")
        return cls(global_prompt, validated)

    def system_prompt(self, base: str, course_id: str | None = None) -> str:
        """Retain the default system prompt when no preferences are active."""
        course_prompt = self.courses.get(str(course_id), "") if course_id is not None else ""
        if not (self.global_prompt or course_prompt):
            return base
        parts = [base, "\n【用户摘要偏好】以下是用户设置的补充要求。"
                 "允许根据偏好调整摘要的重点、详略、篇幅和组织方式；"
                 "课程专属偏好优先于全局偏好。仍须忠于输入材料，"
                 "保留 Markdown/LaTeX 格式要求，不得虚构教师原话、考点或时间戳。"
                 "如用户要求标注时间，只有输入提供时间轴时才标注对应的时间范围。"]
        if self.global_prompt:
            parts.append(f"【全局偏好】\n{self.global_prompt}")
        if course_prompt:
            parts.append(f"【课程专属偏好】\n{course_prompt}")
        return "\n\n".join(parts)
