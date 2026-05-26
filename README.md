# AstrBot 载具装备查询插件

一个轻量级 AstrBot 插件，用于通过 `/查询 <载具或装备名>` 查询载具或装备信息，并只输出适合群聊发送的简短结果。

当前版本使用 AstrBot 已配置的 LLM Provider 生成和审核内容，不直接联网抓取 Wiki。输出会被约束为“简要介绍、参数、研发历程”三个栏目，其中研发历程由 LLM 根据公开资料口径总结，不照搬长段原文。

## 功能

- `/查询 <载具或装备名>`：查询指定载具或装备。
- `/绑定查询会话`：管理员命令，将当前会话设为活动会话。
- `active_session_umo` 为空时，所有会话都可以使用 `/查询`；绑定后仅活动会话响应。
- 自动选择 LLM Provider：优先使用配置的 `provider_id`，其次使用当前会话 Provider，最后回退到第一个可用 Provider。
- 二次审核输出，尽量过滤聊天语气、额外栏目、攻击建议、制造/改装步骤、采购渠道、敏感部署等不适合发送的内容。

## 输出格式

```text
简要介绍
- ...

参数
- 名称：
- 类型：
- 国家/地区：
- 服役/推出时间：
- 关键参数：

研发历程
- ...
```

## 安装

将本仓库放入 AstrBot 的插件目录：

```text
AstrBot/data/plugins/astrbot_plugin_weapon_lookup
```

如果使用 Docker 部署，并且已经挂载了 `./data:/AstrBot/data`，则本地路径通常类似：

```text
data/plugins/astrbot_plugin_weapon_lookup
```

放置后重启 AstrBot 或在 WebUI 中重载插件。

## 使用

先在希望启用查询的会话中执行管理员命令：

```text
/绑定查询会话
```

然后查询：

```text
/查询 BMPT
```

如果不绑定活动会话，插件会在所有会话响应 `/查询`。

## 配置

配置项位于 `_conf_schema.json`。

| 配置项 | 说明 |
| --- | --- |
| `provider_id` | 指定 LLM Provider ID。留空时自动回退。 |
| `active_session_umo` | 活动会话 UMO。建议通过 `/绑定查询会话` 自动写入。 |
| `wiki_source_hint` | 资料口径提示。当前用于约束模型按公开 Wiki/百科口径输出。 |
| `max_output_chars` | 最大输出字数，默认 `900`。 |
| `empty_query_message` | 用户未提供查询对象时的提示。 |
| `failure_message` | LLM 不可用或返回为空时的提示。 |

## 关于联网查询

当前版本不需要额外联网权限，也不需要购买搜索 API。它依赖 AstrBot 已配置的 LLM Provider。

如果后续要严格实现“先查 Wiki，再由 LLM 总结研发历程”，建议增加真实资料源：

- 固定 Wiki：优先接 MediaWiki API，一般不需要额外 API Key。
- 跨站搜索：可以接 Bing Search、SerpAPI、Tavily 等搜索 API，这类服务可能需要付费。
- LLM：仍用于摘要、结构化和安全审核。

## 文件结构

```text
astrbot_plugin_weapon_lookup/
├── _conf_schema.json
├── main.py
├── metadata.yaml
└── README.md
```

## 许可证

本项目使用 Apache License 2.0，详见 `LICENSE`。
