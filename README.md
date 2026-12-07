# 古树名木保护管理系统

古树保护工程师、巡护技师和养护专员共同管理古树名木保护信息，记录生长监测数据，制定养护方案后按规程编制保护档案。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/routers/fertilizer_basis.py  施肥检测依据与库存专用接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/fertilizer_basis.py  检测依据筛选/调整快照/留料核销
│   ├── app/fertilizer_store.py  肥料库存与检测结论留痕（独立 SQLite 库）
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 古树登记 | `tree_register` | 古树档案 | 古树编号、树种名称、树龄估算 |
| 生长监测 | `growth_monitor` | 监测记录 | 监测编号、古树编号、新梢长度 |
| 土壤检测 | `soil_test` | 检测记录 | 检测编号、古树编号、有机质含量 |
| 养护方案 | `conserve_plan` | 养护方案 | 方案编号、古树编号、养护类型 |
| 病虫害防治 | `pest_control` | 防治记录 | 防治编号、古树编号、害虫种类 |
| 空洞探测 | `cavity_detect` | 探测记录 | 探测编号、古树编号、探测方法 |
| 修剪记录 | `pruning_record` | 修剪记录 | 修剪编号、古树编号、修剪部位 |
| 支撑加固 | `support_install` | 加固记录 | 加固编号、古树编号、支撑类型 |
| 根系保护 | `root_protect` | 保护记录 | 记录编号、古树编号、根系裸露 |
| 树干测量 | `trunk_measure` | 测量记录 | 测量编号、古树编号、胸径CM |
| 叶片分析 | `leaf_analysis` | 分析记录 | 分析编号、古树编号、叶片含氮 |
| 灌溉记录 | `irrigation_log` | 灌溉记录 | 灌溉编号、古树编号、灌溉方式 |
| 铭牌管理 | `heritage_sign` | 铭牌档案 | 铭牌编号、古树编号、铭牌材质 |
| 光照条件 | `light_condition` | 光照记录 | 记录编号、古树编号、光照强度 |
| 风险评估 | `risk_assess` | 评估记录 | 评估编号、古树编号、倒伏风险 |
| 施肥方案 | `fertilizer_plan` | 施肥记录 | 施肥编号、古树编号、肥料类型 |
| 周边环境 | `surround_env` | 环境记录 | 记录编号、古树编号、硬化面积 |
| 繁殖培育 | `propagation` | 繁殖记录 | 繁殖编号、母树编号、繁殖方式 |
| 应急救护 | `emergency_rescue` | 救护记录 | 救护编号、古树编号、受灾类型 |
| 保护档案 | `archive_report` | 档案记录 | 档案编号、古树编号、档案类型 |

## 施肥检测依据与库存（fertilizer-basis）

施肥方案调整与有限肥料领用的关联规则独立于通用资源路由，前端入口为侧边栏
「施肥依据与库存」（`/fertilizer-basis`），接口前缀 `/api/fertilizer-basis`。
库存、留料与检测结论留痕存放在独立库 `runtime/fertilizer.sqlite3`，不计入 20 个业务模块。

- **调整前筛选可用检测记录**：`GET /soil-tests?tree_code=&sample_date=`。
  仅同时满足「古树编号一致、结论已公布（非`已检测`）、结论为`养分不足`」的样本进入
  `可用记录`；其他树的不足记录、未公布样本、达标/已改良样本进入 `排除记录` 并注明原因。
- **调整快照**：`POST /plans/{plan_id}/adjust` 生效调整时固化当时检测结论；
  `GET /plans/{plan_id}/audit` 回查历次快照。样本之后更正结论或退出候选列表，
  已生效调整仍保留原采样结论，且标注「结论是否已更正 / 是否仍在候选列表」。
- **留料与核销**：`POST /applications` 申领（库存不足按剩余量部分留料）、
  `.../confirm` 库管确认留料、`.../withdraw` 退出候选（留料不释放）、
  `.../restore` 复查改回不足后恢复资格、`.../issue` 实际领用（先核验检测依据再核销）。
- **两侧回查**：`GET /inventory` 库管查看每批次为各申请保留多少、已核销多少；
  `GET /soil-tests/{id}/usage` 土壤检测侧查看样本用量是否已核销。

场景核算（批次总量 12 千克）：S1 申领并留料 8 千克未领取 → S1 退出候选，8 千克仍保留、
可用仅余 4 千克 → 第二笔申领 8 千克只能部分留料 4 千克 → S1 复查改回养分不足并恢复资格 →
原申请仍可按原用量领用 8 千克，第二笔可领 4 千克，批次最终核销出库 12 千克。

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
