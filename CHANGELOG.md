# 开发日志 (Changelog)

本项目遵循 [Semantic Versioning](https://semver.org/) 规范，记录 Lumina Control 从多显卡硬件排障原型到 v0.9.0 跨平台版的全部演进历程。

---

## [0.9.0] - 2026-12-31

### 新增 (Added)
- **原生 macOS 支持（Apple Silicon M1–M4 & Intel Mac）**：
  - 新增 `src/lumina_control/backends/macos_backend.py`（零额外 Python 依赖，直接调用系统框架）：
    - **CoreGraphics 显示器枚举**：获取多屏拓扑、分辨率、主屏、厂商/型号/序列号及友好显示器名称。
    - **Apple 原生背光后端 (`MacBuiltInBackend`)**：通过 `DisplayServices`（含 `CoreDisplay` 回退）直接硬件控制 MacBook 内置 Retina 屏、iMac 及 Apple Studio/Pro Display 亮度。
    - **CoreGraphics 每屏独立 Gamma LUT (`MacGammaBackend`)**：支持外接显示器软调光与跨屏 6500K–2700K 护眼色温，含自愈检测与退出自动 `CGDisplayRestoreColorSyncSettings()` 还原。
  - **macOS 原生桌面体验适配**：顶部菜单栏下拉浮窗定位、LaunchAgent (`~/Library/LaunchAgents/io.lumina.control.plist`) 免管理员开机自启、CoreGraphics 空闲时长追踪、Finder 一键定位日志包与 `~/Library/Application Support/LuminaControl` 规范配置目录。
- **macOS 打包与 GitHub Actions 双平台自动构建发布**：
  - 新增 `packaging/lumina_control_macos.spec`（`LSUIElement=True` 纯菜单栏应用）与 `packaging/build_macos.sh`（自动生成 `.icns`、`LuminaControl.app`、`.dmg` 与 `.zip`）。
  - 新增 `.github/workflows/release.yml`：推送 `v*` 标签自动在 `windows-latest` 与 `macos-latest` 云端运行全量单元测试、构建双平台安装包，并通过仓库内置 `GITHUB_TOKEN` 自动发布中英双语 GitHub Release。

---

## [0.8.1] - 2026-12-30

### 修复 (Fixed)
- **修复刚启动自动调光慢速滑移期间每 12 秒偶发屏闪（忽明忽暗）的问题**：
  - `SmoothTransitionEngine` 新增 `is_monitor_transitioning(monitor_id)` 状态查询。
  - `DisplayManager.verify_and_heal_gamma()` 在显示器亮度或护眼色温正在进行无感缓动滑移时自动跳过自愈检查，彻底避免自愈守护与慢速缓动线程互相抢写导致的 12 秒周期闪烁；待滑移稳定后再恢复静默守护。

---

## [0.8.0] - 2026-12-30

### 修复 (Fixed)
- **修复双显卡环境每 10–20 分钟偶发黑屏并恢复默认亮度/色温问题**：
  - **单屏直连 dxva2**：运行时硬件 DDC/CI 写入改为直接通过目标屏幕 `HMONITOR` 发送 `dxva2.SetVCPFeature`，彻底摆脱 `screen_brightness_control` 每次写入都重新初始化 WMI COM 并枚举双显卡全部物理显示器的高风险开销与句柄泄漏隐患。
  - **驱动调用全局串行化与同帧合并**：新增进程级 `DISPLAY_DRIVER_LOCK` 串行化 `dxva2` 与 `SetDeviceGammaRamp` 调用；亮度与护眼色温在同一过渡帧合并为**单次原子 Gamma LUT 写入**，软件 Gamma 刷新上限调整至 20Hz (`50ms`)，并增加字节级相同 LUT 跳过逻辑。
  - **自适应调度去重与气象并发锁**：`AdaptiveScheduler` 仅在目标值真实变化时派发调整；`OpenMeteoClient` 增加线程锁避免主线程与后台线程并发重复请求。
  - **Gamma LUT 自愈守护与系统显示事件捕获**：监听 Win32 `WM_DISPLAYCHANGE` / `WM_POWERBROADCAST` 事件，并增加 12 秒一次的零写入只读检测——即便外部驱动、系统校准加载器或休眠唤醒意外清空 Gamma 表，也会自动记录日志并恢复当前亮度与护眼色温。
- **修复设置面板切换「控制模式」与「运行模式」后控制面板不同步的 Bug**：
  - 修复 PySide6 将 `BackendKind(str, Enum)` 存入 `QComboBox` 时退化为普通 `str` 导致 `isinstance(..., BackendKind)` 静默失败的问题。
  - `switch_backend()` 切换控制模式（如 `Gamma ↔ 遮罩`）时现在会无缝保留当前逻辑亮度与护眼色温，不再跳回 100% / 6500K，且浮窗角标即时同步更新。
  - 切换自适应「运行模式」下拉框时立即同步更新控制面板的自动状态标签。

### 简化与优化 (Changed)
- **移除与「平衡亮度映射」重复的基底亮度/基底护眼输入项**：各显示器硬件亮度差异统一由「显示器与校准 → 三点平衡亮度映射曲线（最低/中点/最高）」按每屏独立精准校准，保留独立的「色温科学调节」开关与简洁的「科学调节幅度（混合强度）」滑块。

---

## [0.7.0] - 2026-12-30

### 新增 (Added)
- **科学/自动调光「无感超慢缓动」过渡**：
  - 升级 `SmoothTransitionEngine` 支持按通道动态下发速率上限 (`max_rate_per_sec`)、独立时间常数 (`tau_override`) 与超细微步进阈值 (`epsilon=0.04`)。
  - 科学自适应或自定义计划自动调整亮度/色温时，默认以 **1.2%/秒** 的超慢速率平滑滑移（Gamma 软调光屏每帧以 ~0.04% 浮点微步连续变化；DDC/CI 硬件屏每 1% 间隔 ~0.85 秒以上），注视屏幕时彻底消除明显阶梯下降感。
  - 手动拖动滑块、快捷键与托盘滚轮继续保持 120ms 跟手响应，一旦用户手动干预立即中断慢速滑移。
  - 在「设置 → 平滑与通用」新增 **科学/自动调光无感缓动速度** 滑块与四档预设（`极柔无感 0.8%/s`、`无感推荐 1.2%/s`、`温和过渡 3.0%/s`、`快速响应 8.0%/s`）。
- **中英文双语界面（默认简体中文，支持实时免重启切换）**：
  - 新增 `src/lumina_control/i18n.py` 双语模块，全面覆盖调光浮窗、6 个设置页、系统托盘菜单、快捷键录制与校验、悬浮 OSD、首次启动城市向导、护眼提醒气泡与科学状态摘要。
  - 在「设置 → 平滑与通用」新增 **界面语言 / Language** 切换下拉框，切换后全部界面即时刷新并持久化保存。

---

## [0.6.0] - 2026-12-30

### 新增 (Added)
- **个人基底数值与干湿混合比（Dry/Wet Mix）**：
  - 针对不同显示器面板最大尼特与出厂色温差异，在「自动调光与护眼」页新增 **基底亮度**、**基底护眼强度** 及 **「以当前屏幕设为基底」** 一键采集按钮。
  - 新增 **干湿混合比（0%–100%）** 滑块与预设（`仅基底 0%` / `轻柔微调 40%` / `均衡推荐 75%` / `完全科学 100%`），科学模型计算公式升级为 `final = baseline + ratio × (scientific - baseline)`，实时状态卡片透明展示 `基底 → 科学参考 → 干湿混合 = 目标值`。
- **色温科学调节独立开关**：支持仅开启「亮度科学自适应」而保持用户手动设定的护眼色温，不再强制联动变黄。
- **一次性首次启动城市设置向导**：替换原有的每次启动定位隐私弹窗。仅在首次前台运行且未设置过时弹出，引导用户输入城市名（如 `北京`、`上海`、`Sydney`）查询公开城市中心坐标，也支持一键跳过，后续绝不反复打扰。
- **开源发布文档**：新增 `LICENSE` (MIT)、`CHANGELOG.md`、`RELEASE_NOTES.md` 及完整版 `README.md`。

### 优化与移除 (Changed / Removed)
- 移除不必要的 IP 粗定位与坐标截断逻辑（城市搜索本身仅反查公开城市中心坐标，不读取设备 GPS 或精确地址），恢复 4 位小数标准城市中心经纬度。

---

## [0.5.0] - 2026-12-30

### 新增 (Added)
- **每屏独立护眼强度调节**：在调光浮窗的护眼区新增可折叠「分屏护眼」子滑块列表，允许在异构双屏上分别设置不同暖色强度；「一键暂停」与「恢复」均能精确保留每块屏幕各自的护眼强度。
- **Windows 开机自启**：通过注册表 `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` 写入 `--hidden` 静默托盘启动项，无需管理员权限。
- **关于与一键反馈页**：展示软件版本、许可证、GitHub 仓库、赞赏入口，以及 **一键打包日志并创建 GitHub Issue**（自动收集 `lumina_control.log`、`diagnose_latest.txt` 与脱敏配置 `config_sanitized.json`，打开资源管理器并跳转预填环境信息的 Issue 页面）。
- **生态扩展预留接口**：新增 `SmartHomeProvider`（含 `WebhookSmartHomeProvider` 通用 HTTP Webhook 桥接，便于对接 Home Assistant / 米家 / 华为智慧生活 / Apple HomeKit）与 `VisionWellnessProvider`（面向未来摄像头坐姿/歪头/用眼距离提醒的零依赖接口）。

### 修复与优化 (Fixed / Improved)
- **防遮挡纵向滚动条**：设置页全部采用 8px 半透明极简纵向滚动条并预留右侧 18px 安全留白，彻底消除滚动条遮挡控件的问题。
- **20-20-20 护眼轻提醒延长至 8 秒**：提升托盘通知可读性。

---

## [0.4.0] - 2026-12-30

### 新增 (Added)
- **阶段 3 · 权威论文驱动的科学自适应调光引擎**：
  - **环境光模型**：基于 Silverstein & Merrifield (1988, SPIE) 幂函数自适应模型 `L = k·E^c` 与 ISO 9241-303:2011 办公室 500 lx 基准；免费免 Key 接入全球可用的 **Open-Meteo** 实时太阳辐射与云量 API（15 分钟缓存），断网自动无缝回退至本地 **NOAA 天文太阳高度角模型**，并预留 `AmbientLightProvider` 硬件传感器接口。
  - **昼夜节律保护**：依据 Brown et al. (2022, *PLOS Biology*) 专家共识与 CIE S 026:2018 / ISO/TR 9241-610:2022，日间维持清爽日光色温，睡前 ≥3 小时平滑压低亮度并渐进暖化，减少 460–490 nm 蓝光对褪黑素的抑制。
  - **持续用眼视疲劳保护**：基于 Win32 `GetLastInputInfo` 追踪真实连续活跃用屏时长（离开电脑 3 分钟自动清零），参考 Sheppard & Wolffsohn (2018, *BMJ Open Ophthalmology*) 在超长连续用眼时触发温和降亮与额外暖色保护，并提供可选 20-20-20 远眺提醒。
  - **自定义 24 小时时间计划**：支持多关键帧跨午夜余弦平滑插值，以及手动调光后的自动暂缓保护（默认 30 分钟，可一键解除）。
- **阶段 4 · 跨显卡全屏护眼色温调节**：通过每屏独立 Win32 `SetDeviceGammaRamp` 16-bit LUT 实现 6500K → 2700K 黑体色温曲线（硬件 DDC/CI 屏执行纯色温滤波、Gamma 软调光屏融合亮度×色温一次写入），程序退出自动还原原始 Gamma 表。

### 优化 (Improved)
- **调光浮窗轻量化重构**：移除多余图标装饰，升级为极简圆形滑块把手，增加护眼强度滑块、实时色温显示与「暂停护眼」一键开关。
- **可点击性增强**：自研 `StepperSpinBox` 上下双层独立大按钮微调控件，替代 Qt 原生过小的上下箭头。

---

## [0.3.0] - 2026-12-30

### 新增 (Added)
- **空间方向键与数字键选屏**：呼出调光面板后，支持按显示器物理相对位置使用 `←`/`→` 切换屏幕、`0` 选全部、`1–9` 直选单屏、`↑`/`↓` 微调亮度、`Esc` 隐藏。
- **直接键入式快捷键录制器 (`HotkeyCaptureEdit`)**：点击输入框直接按下键盘组合键录制，实时校验合法性与内部/系统占用冲突，提供「恢复默认快捷键」按钮。
- **品牌视觉识别**：新增矢量渐变太阳/光环 Logo 与多分辨率 `.ico` 图标（嵌入窗口标题栏、系统托盘与 PyInstaller `.exe`）。

### 修复与架构升级 (Fixed / Changed)
- **重写联动逻辑**：「联动」按钮仅作用于「全部显示器」滑块，各显示器独立滑块永远只控制自身，避免误操作拖偏其他屏幕。
- **修复 Win11 托盘图标悬停滚轮无响应**：改为在 GUI 主线程每 400ms 结合 `QApplication.screenAt` DPI 缩放缓存物理矩形，低级鼠标钩子线程仅无锁读取缓存矩形。
- **修复旧款双显卡偶发 2–4 分钟短暂黑屏（WDDM TDR 风险）**：
  - 当 AMD ADL 检测无支持 DDC 的屏幕时，立即释放 `atiadlxx.dll` 上下文，不再常驻占用驱动句柄；
  - 将软件 Gamma 平滑过渡频率上限限制在 ~33Hz (`30ms` 间隔)，避免高频 LUT 写入触发显卡驱动超时重置；
  - 新增 `screenAdded` / `screenRemoved` 操作系统显示事件日志追踪。
- **设置面板布局优化**：全面禁用水平滚动条，采用响应式纵向卡片堆叠。

---

## [0.2.0] - 2026-12-30

### 新增 (Added)
- **非线性指数缓出平滑过渡引擎 (`SmoothTransitionEngine`)**：拖动滑块时瞬间跟手响应，接近目标亮度时非线性柔和收尾，彻底消除线性步进的嵌顿感。
- **界面解耦**：将设置项从系统托盘浮窗剥离为独立的 Win11 风格多页签 `SettingsWindow`（显示器与校准、平滑与通用、快捷键、诊断日志）。
- **全局快捷键、悬浮 OSD 与外设扩展层**：基于 Win32 `RegisterHotKey` 支持长按连续调光与底部悬浮 OSD 亮度条；抽象 `InputProvider` 接口并预留 `ExternalPeripheralStub` 供未来 USB HID 旋钮/外设 PR 扩展。
- **AMD ADL GPUOpen 原生探测升级**：使用 `ADL2_Display_DisplayInfo_Get` + `ADL2_Display_DDCBlockAccess_Get` 探测老款 Radeon 显卡（在实机 RX550 上证实驱动/硬件层返回全零响应，自动安全降级至每屏独立 Gamma 软调光）。

---

## [0.1.0] - 2026-12-29

### 新增 (Added)
- **异构多显卡单面板统一控制原型**：针对「Intel 核显 + AMD RX550 独显同时驱动两台 AOC Q2490W1，且 RX550 无法通过 DDC/CI 调光」的真实痛点立项。
- 实现自动降级多后端调度链：`WMI`（笔记本内屏） → `DDC/CI`（标准硬件背光） → `AMD ADL` → `Gamma Ramp`（GDI 独立每屏 LUT 软调光） → `Overlay`（点击穿透半透明遮罩兜底）。
- 支持从 Windows 注册表解析真实 EDID 显示器型号、自定义重命名、每屏三点平衡亮度校准曲线（最小/中点/最大输出）。
- 建立 UTF-8 轮转日志系统 (`logs/lumina_control.log`)、`--diagnose` 诊断报告与 PyInstaller 精简绿色免安装打包脚本（`PySide6-Essentials` + 无用 Qt 模块裁剪）。
