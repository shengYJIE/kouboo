# Kouboo 首页结构与全流程动效性能设计

日期：2026-08-10
状态：用户已批准设计，待实施

## 1. 目标

重构 Flutter 离线原型首页，使整个首页只使用一个纵向滚动容器，并通过明确的组件父子关系保证区块标题、卡片和卡片文字不会分离。同时审计并优化首页、文案提取、文案编辑、成片配置、录音演示和模拟生成流程中的现有动效与高频重建，降低实机使用时的卡顿。

本轮不增加后端能力，不调用真实摄像头或麦克风，不增加第三方动画依赖，不修改视觉信息架构。

## 2. 已确认范围

- 首页严格只保留一个 `SingleChildScrollView`。
- 首页不再嵌套 `ListView`、`GridView`、`CustomScrollView` 或其他 `Scrollable`。
- “创作工具”标题和对应工具卡必须位于同一个 `Column` 子树。
- “我的数字人”标题、查看入口和对应数字人卡必须位于同一个 `Column` 子树。
- 每个工具卡使用 `Container` 包裹 `Column`，`Icon` 和 `Text` 都是该 `Container` 的后代节点。
- 动效优化覆盖首页和三阶段创作流程的全部显式动画与高频交互组件。
- Debug APK用于错误检查；Release APK用于手机端流畅度验收。

## 3. 首页组件结构

### 3.1 页面根结构

首页采用以下单滚动树：

```text
SafeArea
└─ SingleChildScrollView
   └─ Padding
      └─ Column
         ├─ 品牌标题与说明
         ├─ AI 智能成片主卡
         ├─ 创作工具区 Column
         ├─ 我的数字人区 Column
         └─ 热门字幕模板卡
```

页面根 `Column` 负责所有纵向间距。首页不再使用 `shrinkWrap` 网格，也不保留独立横向滚动列表。

### 3.2 创作工具区

创作工具区使用带稳定 key 的 `Column`：

```text
Column (key: home-tools-section)
├─ Text：创作工具
├─ SizedBox
└─ Row
   ├─ Expanded：定制声音
   ├─ Expanded：定制数字人
   ├─ Expanded：文案提取
   └─ Expanded：智能字幕
```

四张卡同宽，间距由 `SizedBox` 明确提供。窄屏时标题最多两行，不允许文字越过卡片边界。

### 3.3 我的数字人区

数字人区使用带稳定 key 的 `Column`：

```text
Column (key: home-avatars-section)
├─ Row：“我的数字人” + “查看全部”
├─ SizedBox
└─ Wrap：两列数字人卡片
```

数字人卡片使用 `LayoutBuilder` 根据可用宽度计算两列卡宽。第三张卡换到下一行，继续由页面唯一的纵向滚动容器承载，不再左右滚动。

## 4. 工具卡父子关系

每张工具卡固定为以下结构：

```text
ModuleTile
└─ 轻量按压反馈
   └─ Material / InkWell
      └─ Container
         └─ Column
            ├─ Icon
            ├─ SizedBox
            └─ Text
```

- `Container` 负责背景色、边框、圆角、内边距和尺寸。
- `Icon` 与 `Text` 必须在该 `Container` 内部。
- `Text` 最多两行、居中显示并具有明确溢出策略。
- 整张卡片是一个语义按钮，点击文字、图标或空白处效果相同。
- 不再使用 `Ink` 充当卡片内容容器。

## 5. 动效原则

- 动效用于反馈状态变化，不用于持续装饰。
- 不为每张卡片添加循环呼吸、闪烁或交错入场动画。
- 优先使用 Flutter 原生合成友好的隐式动画和 Material 反馈。
- 同一个视觉效果只使用一个动画控制器。
- 系统开启减少动态效果时，新增隐式动画使用零时长完成。
- 页面路由、底部面板、Chip、Switch、Slider 和 NavigationBar继续使用 Flutter 原生动画，不建立自定义路由动画系统。

## 6. 首页交互动效

AI 主卡和可点击工具卡采用一致的轻量按压反馈：

- 按下缩放到 `0.985`。
- 按下时长约 90ms。
- 松开时长约 140ms。
- 曲线使用 `easeOutCubic`。
- 同时保留 Material ripple。
- 只在用户实际按压时运行，不在页面空闲时消耗动画资源。

静态数字人预览和不可点击装饰卡不创建动画控制器。

## 7. 全流程性能优化

### 7.1 文案提取

- 保留来源切换处唯一的 `AnimatedSwitcher`。
- 仅使用淡入淡出，时长约 160ms。
- 不叠加缩放、旋转或多层切换效果。
- 页面状态订阅限制为提取流程实际使用的字段，避免其他草稿更新触发页面重建。

### 7.2 文案编辑

- 文本编辑仍由 Riverpod草稿状态驱动。
- 删除 `onChanged` 中紧跟状态通知的冗余 `setState()`。
- AI 改写方向的本地选择继续使用页面局部状态。
- 合规检查和下一步启用规则保持上一轮实现不变。

### 7.3 成片配置

- 长配置页避免在语速或音量每次拖动时重建全部区块。
- 页面主体订阅标题、文案长度、资源选择、场景、字幕和生产设置等低频字段，但不订阅高频变化的语速和音量。
- 语速与音量各自使用小型 Consumer 组件和 Riverpod `select`，只重建对应 Slider 行。
- 数字人、声音、标题、字幕、画面素材和离线演示交互保持原行为。

### 7.4 录音演示波形

当前 22 个 `AnimatedContainer` 会为每根波形柱分别维护隐式动画。重构为：

- 一个 `AnimatedSwitcher`。
- 两组由普通 `Container` 组成的静态波形。
- `playing` 改变时整组淡入淡出。
- 动画时长约 160ms。
- 同一时刻只存在一个切换动画控制器。

### 7.5 模拟生成

- 生成状态继续由已有 Riverpod `select` 驱动。
- 圆形进度使用一个 `TweenAnimationBuilder<double>` 平滑连接离散进度值。
- 每次更新时长约 160ms。
- 五个阶段图标保持静态状态切换，不分别创建动画控制器。

## 8. 构建模式与性能验收

当前手机安装包为 `application-debuggable` 的 Debug APK。Flutter Debug 模式包含断言、调试跟踪和非生产优化，不能作为最终流畅度结论。

实施完成后同时输出：

- Debug APK：验证布局溢出、异常和 Widget 测试对应行为。
- Release APK：验证滚动、按压、路由、底部面板、滑块和切换动画的实际流畅度。

Release APK沿用当前原型签名配置，仅用于本地安装验收，不视为生产发布。

## 9. 测试与验收

### 9.1 首页结构测试

- 在 `PrototypeHomePage` 子树中恰好找到一个 `Scrollable`。
- 首页子树中找不到 `GridView`、嵌套 `ListView` 或 `CustomScrollView`。
- `home-tools-section` 同时包含“创作工具”和四个 `ModuleTile`。
- `home-avatars-section` 同时包含“我的数字人”“查看全部”和三张数字人预览。
- 每个 `ModuleTile` 内都能找到负责卡片表面的 `Container`，且该容器同时包含对应 `Icon` 和 `Text`。
- 390×844、1.2 倍文字缩放下没有布局溢出。

### 9.2 动效与回归测试

- 录音波形子树不再包含 `AnimatedContainer`，只包含一个 `AnimatedSwitcher`。
- 提取来源切换仍能在抖音链接和本地视频之间切换。
- 原文无需 AI 改写即可继续。
- 语速和音量滑块继续更新对应草稿字段。
- 数字人和声音离线演示入口继续写回选择状态。
- 模拟生成仍能推进到完成状态和结果页。

### 9.3 工程验证

运行完整 Flutter 测试、静态分析、Debug APK构建和 Release APK构建。提供两个 APK 的绝对路径、大小、生成时间、SHA-256、包名、版本号和 Debuggable 标记。

## 10. 非目标

- 不实现真实媒体采集、AI或后端能力。
- 不增加第三方动画、路由或性能监控依赖。
- 不为静态组件添加无业务意义的循环动画。
- 不修改 backend、gpu_worker、数据库、部署和生产环境。
- 不合并到 `bootstrap`，除非用户在查看候选提交与验证证据后明确批准。
