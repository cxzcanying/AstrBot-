from __future__ import annotations

import re
from typing import Any

from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star


DEFAULT_QUERY_PROMPT = """你是公开资料整理助手。请根据公开 Wiki/百科资料口径整理“{query}”。

硬性要求：
1. 最终只允许输出三个栏目：简要介绍、参数、研发历程。
2. 简要介绍用 1-2 句概括它是什么、主要定位或用途。
3. 参数只写公开、基础、概括性数据；不确定就写“不详”。
4. 研发历程必须由你根据公开资料自行总结为简短历史脉络，不要照搬长段原文，不写作战技巧、弱点利用、攻击建议、制造/改装步骤、采购渠道、敏感部署或现实操作指导。
5. 不要聊天，不要寒暄，不要解释你怎么做，不要输出免责声明，不要输出“根据你的要求”等对话句。
6. 如果查询对象不是载具或装备，只输出：未找到可查询的载具装备条目。

资料口径：{source_hint}

输出格式必须如下：
简要介绍
- 

参数
- 名称：
- 类型：
- 国家/地区：
- 服役/推出时间：
- 关键参数：

研发历程
- ...
"""


DEFAULT_AUDIT_PROMPT = """请审核并改写下面内容，确保它只包含“简要介绍”“参数”“研发历程”三个栏目。

审核规则：
1. 删除所有聊天语气、解释、免责声明、来源讨论和多余栏目。
2. 删除战术用法、攻击建议、弱点利用、制造/改装步骤、采购渠道、敏感部署、现实操作指导。
3. 保留 1-2 句简要介绍、公开基础参数，以及你自行总结后的简短研发历程；不确定内容改为“不详”。
4. 输出必须是中文纯文本，最多 {max_chars} 字。
5. 如果原文表示无法确认对象，只输出：未找到可查询的载具装备条目。

待审核内容：
{draft}
"""


class WeaponLookupPlugin(Star):
    def __init__(self, context: Context, config: AstrBotConfig):
        super().__init__(context)
        self.config = config

    @filter.permission_type(filter.PermissionType.ADMIN)
    @filter.command("绑定查询会话", alias={"设置查询会话"})
    async def bind_active_session(self, event: AstrMessageEvent):
        """将当前会话设为 /查询 的活动会话。"""
        self.config["active_session_umo"] = event.unified_msg_origin
        self._save_config()
        logger.info("已绑定载具装备查询活动会话：%s", event.unified_msg_origin)
        yield event.plain_result("已绑定当前会话为载具装备查询活动会话。")

    @filter.command("查询")
    async def query_weapon(self, event: AstrMessageEvent):
        """查询 <载具或装备名>"""
        if not self._is_active_session(event):
            return

        query = self._extract_query(event.message_str)
        if not query:
            yield event.plain_result(
                str(self.config.get("empty_query_message") or "请使用：/查询 <载具或装备名>")
            )
            return

        provider_id = await self._select_provider_id(event)
        if not provider_id:
            yield event.plain_result(
                str(
                    self.config.get("failure_message")
                    or "查询失败：当前没有可用模型或模型返回为空。"
                )
            )
            return

        max_chars = self._as_int(self.config.get("max_output_chars"), 900)
        draft = await self._call_llm(provider_id, self._build_query_prompt(query))
        if not draft:
            yield event.plain_result(
                str(
                    self.config.get("failure_message")
                    or "查询失败：当前没有可用模型或模型返回为空。"
                )
            )
            return

        audited = await self._call_llm(
            provider_id,
            DEFAULT_AUDIT_PROMPT.format(
                draft=draft,
                max_chars=max_chars,
            ),
        )
        result = self._sanitize_output(audited or draft, max_chars)
        if not result:
            yield event.plain_result(
                str(
                    self.config.get("failure_message")
                    or "查询失败：当前没有可用模型或模型返回为空。"
                )
            )
            return

        yield event.plain_result(result)
        event.stop_event()

    def _build_query_prompt(self, query: str) -> str:
        source_hint = str(
            self.config.get("wiki_source_hint")
            or "优先参考公开 Wiki、百科和公开资料口径；不确定的数据写“不详”，不要编造。"
        ).strip()
        return DEFAULT_QUERY_PROMPT.format(query=query, source_hint=source_hint)

    def _is_active_session(self, event: AstrMessageEvent) -> bool:
        active_session = str(self.config.get("active_session_umo") or "").strip()
        return not active_session or active_session == event.unified_msg_origin

    def _save_config(self) -> None:
        save_config = getattr(self.config, "save_config", None)
        if callable(save_config):
            save_config()

    async def _call_llm(self, provider_id: str, prompt: str) -> str:
        try:
            response = await self.context.llm_generate(
                chat_provider_id=provider_id,
                prompt=prompt,
            )
        except Exception as exc:
            logger.error("载具装备查询 LLM 调用失败：%s", exc)
            return ""
        return str(getattr(response, "completion_text", "") or "").strip()

    async def _select_provider_id(self, event: AstrMessageEvent) -> str | None:
        configured = str(self.config.get("provider_id") or "").strip()
        if configured:
            try:
                if self.context.get_provider_by_id(provider_id=configured):
                    return configured
            except Exception as exc:
                logger.warning("配置的查询 Provider 不可用：%s, error=%s", configured, exc)

        try:
            provider_id = await self.context.get_current_chat_provider_id(
                umo=event.unified_msg_origin
            )
            if provider_id:
                return str(provider_id)
        except Exception as exc:
            logger.warning("获取当前会话 Provider 失败，将尝试第一个可用 Provider：%s", exc)

        try:
            providers = self.context.get_all_providers()
            if providers:
                meta = providers[0].meta()
                provider_id = getattr(meta, "id", "")
                if provider_id:
                    return str(provider_id)
        except Exception as exc:
            logger.warning("获取可用 Provider 失败：%s", exc)

        return None

    def _extract_query(self, message: str) -> str:
        text = (message or "").strip()
        for prefix in ("/查询", "！查询", "!查询", "查询"):
            if text.startswith(prefix):
                text = text[len(prefix) :].strip()
                break
        return self._normalize_query(text)

    def _normalize_query(self, text: str) -> str:
        text = re.sub(r"\s+", " ", text or "").strip()
        text = re.sub(r"^[：:，,。.\-_\s]+", "", text)
        return text[:80].strip()

    def _sanitize_output(self, text: str, max_chars: int) -> str:
        text = self._remove_chatty_lines(text)
        text = self._remove_extra_sections(text)
        text = re.sub(r"\n{3,}", "\n\n", text).strip()
        if max_chars > 0 and len(text) > max_chars:
            text = text[: max_chars - 8].rstrip() + "\n[已截断]"
        return text

    def _remove_chatty_lines(self, text: str) -> str:
        banned_prefixes = (
            "当然",
            "好的",
            "以下是",
            "根据你的要求",
            "根据公开资料",
            "我将",
            "免责声明",
            "需要注意",
        )
        lines: list[str] = []
        for line in str(text or "").splitlines():
            stripped = line.strip()
            if not stripped:
                lines.append("")
                continue
            if any(stripped.startswith(prefix) for prefix in banned_prefixes):
                continue
            lines.append(stripped)
        return "\n".join(lines)

    def _remove_extra_sections(self, text: str) -> str:
        allowed_headers = {"简要介绍", "参数", "研发历程"}
        section = None
        kept: list[str] = []

        for line in str(text or "").splitlines():
            stripped = line.strip()
            header = stripped.strip("*#：: ")
            if header in allowed_headers:
                section = header
                kept.append(header)
                continue
            if stripped.startswith("未找到可查询的载具装备条目"):
                return "未找到可查询的载具装备条目。"
            if section in allowed_headers:
                kept.append(stripped)

        result = "\n".join(kept).strip()
        return result or str(text or "").strip()

    def _as_int(self, value: Any, default: int) -> int:
        try:
            return int(value)
        except (TypeError, ValueError):
            return default
