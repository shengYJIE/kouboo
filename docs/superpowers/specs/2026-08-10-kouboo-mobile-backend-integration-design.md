# Kouboo 移动端后端接入设计

- 日期：2026-08-10
- 状态：设计章节已确认，等待书面规格审阅
- 方案：方案 2——远程数据源与现有视觉状态混合
- 默认生产 API：`https://api.huameiwenhua.cn`
- 目标产物：保持现有 APK 视觉与自由模块操作，并接入真实认证、项目、资源和生成任务

## 1. 目标与非目标

### 1.1 目标

1. 保留当前 `PrototypeShell`、页面布局、导航和模块自由跳转。
2. 复用现有 Riverpod、`ApiClient`、认证、项目、资源和编辑器服务，不引入新的状态管理框架。
3. 新增一个薄的远程协调层，将后端响应映射为现有 `PrototypeState`。
4. 使用真实后端完成登录、项目保存、资源选择、生成任务轮询和成品下载。
5. 在未登录或远程不可用时保留本地试用能力，并保证已经编辑的数据不会被 fixture 覆盖。
6. 用自动化测试和真实 API 端到端测试把关，最后构建并安装 release APK。

### 1.2 非目标

- 不重做视觉页面。
- 不改变首页自由直达与主生成入口的交互结构。
- 不新增另一套状态管理或通用仓储框架。
- 不为字幕、场景、画中画和封面分别建立独立后端 CRUD API。
- 不在本轮切换正式生产入口、部署 ECS 或修改 GPU Worker；只消费已经部署的候选后端。
- 不把 AccessKey、测试账号密码或 Token 写入源码、测试夹具或构建产物。

## 2. 当前事实与契约缺口

源码审计确认后端路由没有全局 `/api` 前缀，实际入口为：

```text
/auth/*
/projects/*
/assets/*
/tasks/*
/scripts/*
/imports/*
```

当前 Flutter 服务仍存在以下不一致：

| 项目 | Flutter 当前假设 | 后端真实契约 | 处理方式 |
|---|---|---|---|
| API 地址 | `https://api.kouboo.com` | `https://api.huameiwenhua.cn` | 改为编译时可覆盖常量 |
| 认证、资源路径 | `/api/auth/*`、`/api/assets/*` | `/auth/*`、`/assets/*` | 统一删除 `/api` 前缀 |
| 项目列表 | 分页对象 | JSON 数组 | 客户端模型适配数组 |
| ID 类型 | 字符串 | 整数 | 网络模型使用整数，页面显示时再转字符串 |
| 项目字段 | `name/config/status/sentences` | `title/config_json/config_version` | 在协调层集中映射 |
| 项目更新 | 客户端假设 PUT/配置子路由 | 后端没有更新路由 | 新增一个版本化 PATCH 路由 |
| 句子更新 | PUT、`index` | PATCH、`position` | 客户端按真实契约调用 |
| 编辑器子资源 | 多个 subtitle/frame-slot/pip 路由 | 后端不存在 | 统一存入项目 `config_json` |
| AI 改写 | `/ai/rewrite` | 有 `CopyService`，但没有公开路由 | 新增项目改写调度路由 |
| 文件上传 | 客户端假设分片会话路由 | 后端提供预签名 PUT URL | 本轮使用后端现有预签名上传契约 |
| 任务输出 | 客户端假设扁平 `video_url` | `output_data` JSON 字符串 | 协调层解析并取得输出资源 ID |

上述差异必须在服务层和协调层一次修正，不允许在页面中零散兼容。

## 3. 架构

```text
ApiClient
  - base URL
  - Authorization
  - 401 刷新与单次重试
        ↓
AuthService / ProjectService / AssetService / TaskService
        ↓
RemoteCoordinator
  - 远程模型 ↔ PrototypeState
  - 同步状态与错误
  - 任务轮询生命周期
        ↓
PrototypeStore
        ↓
现有 PrototypeShell 与页面
```

### 3.1 ApiClient

- 默认 API 地址通过 `String.fromEnvironment` 定义为 `https://api.huameiwenhua.cn`。
- 开发、测试和候选环境通过 `--dart-define=API_BASE_URL=...` 覆盖。
- 所有服务传入以 `/` 开头、无 `/api` 前缀的路径。
- 401 刷新请求不能再次触发刷新拦截；同一个失败请求最多重试一次。
- 刷新失败清除 Session，不记录 Token 到日志。

### 3.2 服务层

服务层只表达后端真实契约：

- `AuthService`：注册、登录、刷新、退出。
- `ProjectService`：项目列表、详情、创建、版本化更新、句子、改写、生成。
- `AssetService`：创建资源记录、使用预签名 URL 上传、列表、详情、下载和删除。
- `TaskService`：任务详情、轮询和取消。

旧的未实现路由方法不得继续进入页面调用链。能删除的无效路径直接删除；仍被其他页面引用的，改为调用真实契约。

### 3.3 RemoteCoordinator

协调层是唯一允许同时接触远程模型与 `PrototypeState` 的组件，职责限制为：

1. 读取 Session 并决定远程模式或本地试用模式。
2. 拉取项目和资源，映射为当前项目卡片和素材卡片。
3. 将 `PrototypeDraft` 序列化为版本化 `config_json`。
4. 将远程项目恢复为 `PrototypeDraft`。
5. 保存时维护 `remoteProjectId`、`configVersion` 和同步状态。
6. 发起生成、轮询任务并映射进度、失败和完成状态。

页面不直接调用 Dio，也不解析后端 JSON。

## 4. 项目配置格式

完整的视觉草稿保存在项目 `config_json` 中。首版格式固定为：

```json
{
  "schema_version": 1,
  "script": "整段口播文案",
  "avatar_asset_id": 101,
  "voice_asset_id": 102,
  "source_audio_asset_id": 103,
  "voice_reference_text": "声音样本对应文本",
  "speech": {
    "speed": 1.0,
    "volume": 1.0
  },
  "scenes": [],
  "subtitle": {},
  "cover": {},
  "production": {}
}
```

规则：

- 后端只校验 JSON 是对象、受支持的 schema 版本、资源 ID 是正整数且属于当前用户。
- 未知字段在读写时保留，便于新客户端向前兼容。
- `script` 是整段编辑的真值；后端句子表用于生成、情绪和版本追踪。
- `config_version` 每次成功更新加一。客户端提交旧版本时返回 `409 Conflict`，不得覆盖服务器新版本。
- 客户端收到未知 `schema_version` 时保留原 JSON，并阻止覆盖式保存，提示升级应用。

## 5. 最小后端补充

### 5.1 更新项目

新增：

```text
PATCH /projects/{project_id}
```

请求字段：

```json
{
  "title": "可选的新标题",
  "config_json": "可选的 JSON 字符串",
  "config_version": 3
}
```

行为：

- 只允许项目所有者更新。
- `config_version` 必须等于当前版本，否则返回 409。
- 验证配置中引用的资源属于当前用户且未删除。
- 更新成功后版本加一并返回完整 `ProjectResponse`。

### 5.2 AI 改写

新增：

```text
POST /projects/{project_id}/rewrite
```

该路由复用现有 `CopyService.rewrite_project`，返回任务对象。客户端轮询 `/tasks/{task_id}`，成功后从 `output_data` 读取候选文案。用户确认候选文案后才写入草稿和项目，模型不得直接覆盖原文。

不新增字幕、场景、画中画和封面专用路由。

## 6. 数据流

### 6.1 启动与认证

```text
应用启动
→ 读取 Session
→ 无 Token：本地试用模式
→ 有 Token：拉取 /projects 与 /assets
→ 成功：映射远程数据
→ 认证失败且刷新失败：清 Session，回到登录/本地试用
→ 网络失败：保持本地状态并显示离线提示
```

远程数据只有在成功解析后才能替换 fixture。空列表是合法远程结果；请求失败不是空列表。

### 6.2 创建和保存

```text
编辑本地草稿
→ 首次保存：POST /projects
→ 保存 remoteProjectId/configVersion
→ 后续保存：PATCH /projects/{id}
→ 同步句子差异
→ 标记已同步
```

保存期间继续保留本地值。失败时标记“未同步”，不得恢复成旧的远程值。

### 6.3 资源上传

```text
选择本地文件
→ POST /assets 获取 asset_id 与 upload_url
→ 对 upload_url 执行 PUT，并报告上传进度
→ GET /assets/{id} 确认记录
→ 将 asset_id 写入草稿
```

本轮不声称支持断点续传：当前后端没有分片会话路由，现有 Flutter `MultipartUploader` 指向不存在的接口。若真实大文件测试证明单次 PUT 不满足要求，再单独设计 OSS Multipart Upload 会话；不能用客户端永久 AccessKey 实现。

### 6.4 生成和结果

生成前必须具备：

- `source_audio_asset_id`
- `voice_asset_id`
- `voice_reference_text`
- `avatar_asset_id`

流程：

```text
保存最新草稿和句子
→ POST /projects/{id}/generate
→ 保存 task_id
→ GET /tasks/{task_id} 轮询
→ completed：解析 output_data
→ 根据 output_asset_id 获取 /assets/{id}/download
→ 预览、下载或系统分享
```

轮询在页面离开或协调层销毁时取消；同一个任务只能存在一个轮询循环。

## 7. 状态和错误处理

协调层至少表达以下状态：

```text
mode: localTrial | remote
sync: clean | saving | dirty | failed
auth: unknown | authenticated | unauthenticated
generation: idle | pending | processing | completed | failed | cancelled
```

规则：

- 未登录：允许浏览和编辑 fixture 草稿，但生成前要求登录。
- 后端不可用：保留当前页面和本地编辑值，显示离线提示与重试入口。
- Token 刷新失败：清除 Session；不循环刷新。
- 单模块保存失败：状态变为 dirty/failed，保留值并允许重试。
- 409：先提示远程版本已更新，不自动覆盖；用户重新加载后再编辑。
- 生成失败：展示后端 `error_message`，保留草稿并允许重新提交。
- 任务超时：停止本地轮询但不取消服务器任务，用户可手动刷新状态。
- 已加载远程数据后，fixture 永不自动覆盖远程或本地未同步修改。

## 8. 测试硬闸门

任一闸门失败即停止后续阶段。

### G0：后端契约

- 项目 PATCH 成功、无权访问、资源越权、非法 JSON 和 409 冲突测试通过。
- 改写调度路由成功、项目越权和任务归属测试通过。
- OpenAPI/路由测试确认公开路径无 `/api` 前缀。
- 现有后端回归测试全部通过。

### G1：Flutter 服务层

- `dart format --set-exit-if-changed` 通过。
- `flutter analyze` 无错误。
- API 默认地址及 `--dart-define` 覆盖测试通过。
- 路径、整数 ID、数组响应、`config_json` 和任务 `output_data` 映射测试通过。
- 401 刷新成功、失败和最多重试一次测试通过。
- 现有 Flutter 测试全部通过。

### G2：远程协调层

- 未登录进入本地试用。
- 登录后远程项目和资源替换 fixture。
- 新建、保存、重新打开项目后草稿一致。
- 保存失败不丢本地值，重试后恢复 clean。
- 409 不覆盖远程版本。
- Token 刷新成功/失败路径正确。
- 任务 pending → processing → completed/failed/timeout 映射正确。
- Widget 测试验证离线、未同步、失败和重试提示。

### G3：真实 API E2E

在统一候选后端执行：

```text
注册/登录
→ 创建项目
→ 上传或选择人物、声音和源音频
→ 保存整段文案与视觉配置
→ 发起生成
→ 轮询完成
→ 获取下载 URL
→ 下载文件并用 FFmpeg 探测
```

同时用两个测试用户验证项目、资源、任务和下载均不能越权。

### G4：APK

- 用明确的 `API_BASE_URL` 构建 release APK。
- 安装到 Android 模拟器。
- 完成登录、项目保存、离线回退、任务状态和下载入口冒烟。
- 记录 APK 路径、版本、Git 提交、构建参数和测试日志。

## 9. 发布阻断条件

出现任一条件不得宣称完成或可上线：

- 客户端仍有可达的 `/api/*` 或后端不存在的编辑器路由。
- 静态检查或自动化测试失败。
- 任一跨用户访问测试失败。
- 网络或保存失败会覆盖本地编辑内容。
- 配置并发冲突会静默覆盖。
- 生成显示完成但无法取得有效成品。
- APK 未安装并完成真实 API 冒烟。

## 10. 实施边界和顺序

1. 后端契约补齐并通过 G0。
2. Flutter API 地址、路径和网络模型修正并通过 G1。
3. RemoteCoordinator 接入现有视觉状态并通过 G2。
4. 统一候选版本完成真实 API E2E，通过 G3。
5. 构建、安装和冒烟 release APK，通过 G4。

每一阶段只修改其责任范围；不在集成过程中重做视觉、不部署生产、不引入新框架。

## 11. 完成定义

只有 G0 至 G4 全部通过，且有可复核的命令输出、测试日志、E2E 产物与 APK 路径，才能判定本次“依据现有 APK 效果嵌入后端服务”完成。代码存在、接口能单独返回或 APK 能启动均不足以作为完成依据。
