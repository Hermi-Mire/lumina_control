# Lumina Control

<p align="center">
  <strong>简体中文</strong> | <a href="README_EN.md">English</a>
</p>

<p align="center">
  <strong>跨显卡多显示器亮度与科学护眼控制中心（Windows & macOS）</strong><br/>
  统一接管 DDC/CI 硬件背光与不支持 DDC/CI 的异构显卡屏幕，结合权威光生物学研究实现丝滑、隐私友好的自适应调光与分屏护眼。
</p>

<p align="center">
  <img alt="Platform" src="https://img.shields.io/badge/Platform-Windows%2010%2F11%20%7C%20macOS-0078D6"/>
  <img alt="Python" src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white"/>
  <img alt="GUI" src="https://img.shields.io/badge/GUI-PySide6-41CD52?logo=qt&logoColor=white"/>
  <img alt="Version" src="https://img.shields.io/badge/Version-0.9.0-4E9CFF"/>
  <img alt="License" src="https://img.shields.io/badge/License-MIT-green"/>
</p>

---

## 为什么做 Lumina Control？

许多台式机用户同时使用 **核显 + 独显**（例如 Intel UHD + AMD Radeon RX550），或使用了不支持 DDC/CI 的转接线/老显示器。像 Twinkle Tray 等纯 DDC/CI 工具在这类异构屏幕上往往会直接显示「不支持」，导致两块屏幕无法在一个面板里同步调节。

**Lumina Control** 为每块显示器自动匹配最优通道，并针对多显卡稳定性与人眼舒适度深度打磨：

- **单面板跨显卡统一控制**：同时管理笔记本内屏（WMI）、支持硬件背光的显示器（DDC/CI）、以及 DDC/CI 受限的副屏（独立每屏 Gamma LUT / 遮罩软调光）。
- **丝滑双速非线性过渡**：手动操作采用 120ms 指数缓出（Ease-Out）保持跟手；科学自适应/计划调光自动切换为 **无感超慢缓动（默认 1.2%/秒，可调）**，注视屏幕时彻底消除亮度阶梯跳变感。
- **中英文双语界面**：默认简体中文，支持在「设置 → 平滑与通用」中一键实时切换为 English（免重启）。
- **权威论文驱动的科学调光**：综合室外光照（Open-Meteo 免费全球气象 + 离线 NOAA 天文回退）、昼夜节律与连续用屏时长，结合各屏独立的 **三点平衡亮度映射曲线** 精准适配不同亮度的硬件面板，支持独立开关色温科学调节。
- **双显卡稳定性加固与 Gamma 自愈守护**：运行时单屏直连 `dxva2`、串行化与同帧合并 `SetDeviceGammaRamp` 写入，并自动监测修复系统/显卡驱动偶发清空 Gamma 表的问题。
- **跨显卡分屏护眼色温**：无论是 DDC/CI 屏还是 Gamma 屏，均可全局或**分屏独立**调节 6500K–2700K 护眼暖色，支持一键暂停与退出自动还原。
- **极简隐私与零依赖绿色版**：不读取设备 GPS 或精确位置，仅按用户输入的城市名查询公开城市中心坐标；支持一键打包便携 `.exe` 绿色版（约 29 MB zip）。

---

## 核心特性一览

### 1. 多显卡显示后端与亮度平衡
| 后端通道 | 原理说明 | 典型适用场景 |
| :--- | :--- | :--- |
| **WMI** | 调用 Windows 电源/背光驱动直接调光 | 笔记本内置屏幕 |
| **DDC/CI** | 通过显示线缆 I²C 发送 VCP `0x10` 指令调节硬件背光灯珠 | 大多数现代台式机外接显示器 |
| **AMD ADL** | 调用 AMD Display Library 原生接口探测 DDC | 部分特定 AMD 显卡驱动环境（若硬件返回全零则自动释放句柄并降级，防止 TDR 黑屏） |
| **Gamma Ramp（软调光）** | 调用 Win32 `SetDeviceGammaRamp` 对单屏 16-bit RGB LUT 做伽马衰减与色温滤波 | RX550 等 DDC/CI 被驱动屏蔽的独显或转接线显示器 |
| **Overlay（遮罩兜底）** | 置顶点击穿透半透明黑色遮罩 | 极少数驱动禁用 Gamma LUT 的极端场景 |

> **小贴士**：使用 Gamma 软调光时，软件是在显示器当前物理 OSD 亮度上限内按比例调暗。建议先通过显示器实体按键把该屏幕硬件亮度设在较高档位（如 70%–100%），再由 Lumina Control 统一无级控制。

- 自动解析注册表 **EDID 真实显示器型号**（避免多台同款屏幕只显示「通用即插即用监视器」）。
- 支持 **自定义重命名**、**隐藏屏幕** 与 **三点平衡亮度校准曲线**（0% / 50% / 100% 实际输出映射），轻松拉齐不同显卡或不同型号显示器的体感亮度。

### 2. 科学自适应调光、调节幅度与色温独立开关
- **三点平衡亮度映射 + 科学调节幅度**：每块显示器在「显示器与校准」中独立设定 `0% / 50% / 100%` 实际输出映射以适配硬件面板差异；科学模型支持 `0%–100%` 调节幅度自由控制变化强弱。
- **色温科学调节独立开关**：可单独启用亮度自适应，而不改变用户手动设定的护眼色温。
- **自定义 24 小时时间计划**：支持自定义多个时间点，跨午夜自动余弦平滑插值。
- **手动接管暂缓保护**：一旦手动拖动滑块或按快捷键，自动调光将礼貌暂缓（默认 30 分钟），浮窗随时可一键恢复。

#### 科学模型与权威参考文献
1. **环境光自适应亮度**：
   - Silverstein, L. D., & Merrifield, R. M. (1988). *The ABC's of Automatic Brightness Control*. SPIE. 幂函数自适应定律 $L = k \cdot E^c$ ($c \approx 0.35$)，与 Stevens 幂定律一致。
   - **ISO 9241-303:2011** 办公室工作站 500 lx 参考照度标准；联网通过免费免 Key、全球可用的 [Open-Meteo API](https://open-meteo.com/) 获取实时太阳短波辐射与云量（15 分钟缓存），离线自动切换本地 NOAA 天文太阳高度角模型。
2. **昼夜节律与晚间护眼色温**：
   - Brown, T. M., Brainard, G. C., Cajochen, C., et al. (2022). *Recommendations for daytime, evening, and nighttime indoor light exposure to best support physiology, sleep, and wakefulness in healthy adults*. **PLOS Biology**, 20(3): e3001571.
   - **CIE S 026:2018** / **ISO/TR 9241-610:2022**：日间保持高照度清爽白光（≥250 lx melanopic EDI），睡前 ≥3 小时渐进降亮并暖化至 3400K–2700K（≤10 lx melanopic EDI），降低 460–490 nm 短波蓝光对褪黑素的抑制。
3. **连续用眼视疲劳保护**：
   - Sheppard, A. L., & Wolffsohn, J. S. (2018). *Digital eye strain: prevalence, measurement and amelioration*. **BMJ Open Ophthalmology**, 3(1): e000146.
   - 基于 Win32 `GetLastInputInfo` 追踪真实连续用屏时长（离开键鼠 3 分钟自动清零），超长用眼温和降亮并可开启 8 秒 **20-20-20 护眼轻提醒**气泡。

### 3. 轻量化交互与快捷键体系
- **极简调光浮窗**：无多余装饰图标、圆形滑块把手；「联动」仅控制「全部显示器」滑块，各分屏滑块始终独立操作；内置可折叠「分屏护眼」子滑块。
- **直接键入式快捷键录制**：无需手写 `ctrl+alt`，按下组合键即可录制，自动检测语法与冲突，支持恢复默认。
- **空间方向键 & 数字键选屏**：按 `Ctrl + Alt + B` 呼出面板后：
  - `←` / `→`：按显示器真实物理桌面相对位置左右切换选中屏幕
  - `0`：选中全部显示器；`1`–`9`：按编号直选单块屏幕
  - `↑` / `↓`：调节所选屏幕亮度；`Esc`：收起面板
- **托盘图标悬停滚轮调光**：鼠标悬停在任务栏托盘图标上滚动滚轮即可无级调光，同步显示底部悬浮 OSD 亮度条。
- **免管理员开机自启**：写入 `HKCU\...\Run` 静默托盘启动（`--hidden`）。

---

## 默认快捷键

| 快捷键 | 功能 |
| :--- | :--- |
| `Ctrl + Alt + ↑` | 增加亮度（支持长按连续平滑调光） |
| `Ctrl + Alt + ↓` | 降低亮度（支持长按连续平滑调光） |
| `Ctrl + Alt + B` | 呼出 / 隐藏调光面板 |
| 托盘图标悬停 + 鼠标滚轮 | 全局无级调光 |

---

## 面向社区与 PR 的插件化扩展架构

Lumina Control 为暂未强绑定具体硬件的未来场景预留了干净的零依赖抽象接口，欢迎提交 PR：

| 扩展接口 | 所在模块 | 用途说明 |
| :--- | :--- | :--- |
| `InputProvider` | `src/lumina_control/input/base.py` | 接入 USB HID 物理旋钮（Surface Dial / QMK 旋钮）、MIDI 控制器等外设无级调光 |
| `AmbientLightProvider` | `src/lumina_control/adaptive/weather.py` | 接入 Windows ALS 传感器、USB 环境光传感器（如 BH1750 / VEML7700）替代气象估算 |
| `SmartHomeProvider` | `src/lumina_control/extensions.py` | 联动台灯/环境灯（已内置 `WebhookSmartHomeProvider`，可直连 Home Assistant 进而桥接米家、华为智慧生活与 Apple HomeKit） |
| `VisionWellnessProvider` | `src/lumina_control/extensions.py` | 面向未来可选摄像头坐姿/歪头/距离监测的健康用眼提醒插件 |

---

## 快速开始（源码运行与打包）

### 1. 创建环境并运行
```powershell
git clone https://github.com/Hermi-Mire/lumina_control.git
cd lumina_control

python -m venv .venv
.\.venv\Scripts\pip.exe install -e ".[dev,packaging]"

# 启动 GUI
.\.venv\Scripts\python.exe -m lumina_control

# 或仅运行多显卡后端诊断
.\.venv\Scripts\python.exe -m lumina_control --diagnose
```

### 2. 运行单元测试
```powershell
.\.venv\Scripts\pytest.exe -v
```

### 3. 构建绿色免安装版
```powershell
powershell -ExecutionPolicy Bypass -File .\packaging\build_portable.ps1
```
构建完成后将在 `dist\LuminaControl\` 生成免安装目录，并自动打包 `dist\LuminaControl-portable.zip`（内含 `LuminaControl.exe` 与 `运行诊断.bat`）。

---

## 跨平台支持（Windows & macOS）

- **Windows 10 / 11**：完整支持 Win32 多显卡拓扑、WMI、单屏直连 `dxva2` DDC/CI、AMD ADL、每屏独立 Gamma LUT、点击穿透遮罩、全局快捷键与托盘滚轮调光。
- **macOS（Apple Silicon M1–M4 & Intel）**：零额外依赖直连 macOS `CoreGraphics` + `DisplayServices`/`CoreDisplay` 框架，支持内屏/Apple Display 原生硬件背光、外接屏每屏独立 Gamma 软调光与 6500K–2700K 护眼、菜单栏顶部弹出浮窗、LaunchAgent 登录自启、全球（含南半球如澳大利亚）Open-Meteo + NOAA 科学自适应调光。
  - **macOS 首次打开提示**：由于开源免费构建使用本地自签名（Ad-hoc sign），首次从 Release 下载解压后如遇 Gatekeeper 提示「无法验证开发者 / 已损坏」，在终端运行一次即可放行：
    ```bash
    xattr -cr /Applications/LuminaControl.app
    ```

---

## 诊断、反馈与支持

- **一键反馈**：在应用内打开「设置 → 关于与反馈」，点击 **「一键打包日志并反馈 (GitHub Issue)」**，即可生成包含日志、多显卡诊断与脱敏配置的压缩包并直达 Issue 提交页面。
- **发布说明**：[简体中文 Release Notes](RELEASE_NOTES.md) · [English Release Notes](RELEASE_NOTES_EN.md) · [更新日志](CHANGELOG.md)
- **许可证**：本项目基于 [MIT License](LICENSE) 开源。
- <a id="sponsor"></a>如果 Lumina Control 让您的多屏工作更舒适，欢迎点亮一个 **Star**！
