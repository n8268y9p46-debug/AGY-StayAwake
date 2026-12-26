# Changelog

## 2026-12-26

- **保活线程与关机拦截修复** (`main.py`)：将所有 `SetThreadExecutionState` 调用收敛到单一专属保活线程 `KeepAwakeWorker`（由 `_wake_event` 即时唤醒响应开关与退出释放），修复跨线程调用导致防休眠开关失效的问题；将 `ShutdownBlockReasonCreate` / `Destroy` 派发至创建 HWND 的 WinForms UI 线程执行；退出时调用 `DestroyIcon` 释放 `LoadImageW` 图标句柄；`BridgeApi.toggle_maximize()` 改用 `IsZoomed(hwnd)` 查询真实窗口最大化状态。
- **前端历史视图与 Markdown 修复** (`ui/index.html`)：查看历史会话时后台流输出写入离屏 `DocumentFragment` 缓存，避免污染当前历史 DOM，切回实时视图时完整还原；为场景切换加入 `scenarioEpoch` 中止令牌，`actNextScenario` 立即中止当前场景防止跳场景；修复 `renderMarkdownLite` 过滤空单元格导致的表格列左移问题。
