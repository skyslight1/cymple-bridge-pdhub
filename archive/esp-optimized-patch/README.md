# 归档：早期纯 Wi-Fi 优化补丁（2026-12-03）

[`cymple-esp-optimized.patch`](cymple-esp-optimized.patch) 保存了项目早期直接基于上游 `Project_Cymple` 的 `esp32-cam` 固件（baseline commit `881c0c9`）做的 9 个文件改动 diff（`+391 / -134` 行），供回顾与对照。

该阶段的核心思路（双核解耦、原生 UDP 套接字、动态节流、原版亮度对齐等）随后已整合进仓库主线的 [`../../firmware/`](../../firmware/) 三模固件中。
