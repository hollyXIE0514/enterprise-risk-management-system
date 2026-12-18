# D0：Tushare 作为数据来源的可行性核查

> 核查日：2026-10-30（北京时间）。仅依据 Tushare 官方公开文档，未使用用户 Token 调用接口；实际账号权限、目标合约覆盖、返回质量及项目使用许可尚未实测或确认。接口文档与权限总表有不一致处，以下分别记录。

## 数据覆盖与接入难度

| 项目需求 | Tushare 官方文档所示能力 | 结论与待验证点 |
| --- | --- | --- |
| 上市公司主体消歧 | [`stock_basic`](https://tushare.pro/document/2?doc_id=25)列证券代码、名称、全称等，文档写 2000 积分起；[`stock_company`](https://tushare.pro/document/2?doc_id=112)列公司全称与统一社会信用代码，文档写 120 积分起 | **低到中难度**。适合生成候选、核对代码，但仍须用该主体原始披露核实集团和子公司关系，不能仅凭匹配名称自动确认。 |
| 公告与年报定位 | [`anns_d`](https://tushare.pro/document/2?doc_id=176)提供公告标题与 PDF URL，官方写明需在权限中心**单独开通“公告数据”**；[`disclosure_date`](https://tushare.pro/document/2?doc_id=162)只是财报披露计划日期 | **中难度**。普通 Token 不代表已有公告权限；拿到 PDF URL 也不等于有批量抓取、留存、送入外部模型或导出权。公告内容仍须回到原始披露核验。 |
| 广期所碳酸锂期货合约 | [`fut_basic`](https://tushare.pro/document/2?doc_id=135)输入交易所代码明确列 `GFEX`，输出合约代码、每手交易单位、报价单位、交割方式与日期等；文档写 2000 积分起 | **中难度**。可作合约索引和交叉检查，但不是交易所现行规则文本；具体品级、临时调整和版本仍要查广期所原件。 |
| 广期所碳酸锂期货历史日行情 | [`fut_daily`](https://tushare.pro/document/2?doc_id=138)有合约代码、交易所、日期、收盘和结算价、成交量与持仓量；文档写 2000 积分起 | **中难度**。先用实际权限核查 `LC` 合约覆盖、历史区间、更新时间、缺失日和结算口径；获准存档及报告展示之前只能做内部测试。 |
| 广期所碳酸锂期权合约与日行情 | [`opt_basic`](https://tushare.pro/document/2?doc_id=158)有行权方式、标的、行权价和到期字段；[`opt_daily`](https://tushare.pro/document/2?doc_id=159)有价格、结算及持仓，但其官方交易所参数列表仅列 `SSE/SZSE/CFFEX/DCE/SHFE/CZCE`，未列 `GFEX`；[期权数据总览](https://tushare.pro/document/2?doc_id=157)同样未列广期所 | **高难度/覆盖待证**。不能从“有期权接口”推断碳酸锂期权可用。需在账号权限和使用许可明确后以实际 `LC` 合约查询验证；未证实前不以 Tushare 承担该分支行情输入。 |
| 期权波动率和贴现输入 | [`opt_daily`](https://tushare.pro/document/2?doc_id=159)列期权成交与结算价，没有列隐含波动率或期权 Greeks；平台另有 [Shibor 利率接口](https://tushare.pro/document/2?doc_id=149) | **高难度**。不得把某个通用利率或历史波动率直接当作产品适用曲线/市场波动率；需另行明确校准方法、合约对应、时间戳和模型验证。 |

## 权限、频率和使用范围

- **用户当前告知其账户为 120 积分（2026-10-30，未登录实测）**。按各接口当前官方页面，`stock_company` 的最低门槛是 120；`stock_basic`、`fut_basic` 和 `fut_daily` 为 2000 起，`anns_d` 需独立开通公告权限。换一家企业不会改变这些接口的积分门槛。[`stock_company`](https://tushare.pro/document/2?doc_id=112)、[`stock_basic`](https://tushare.pro/document/2?doc_id=25)、[`fut_basic`](https://tushare.pro/document/2?doc_id=135)、[`fut_daily`](https://tushare.pro/document/2?doc_id=138)、[`anns_d`](https://tushare.pro/document/2?doc_id=176)
- [权限总表](https://tushare.pro/document/1?doc_id=108)说明积分是**权限门槛而非调用消耗**；[积分频次表](https://tushare.pro/document/1?doc_id=290)又将公告列为独立权限。Token 本身不说明账户积分、接口权限或请求频率，需在账户内核实。
- 期权文档存在公开数字不一致：[`opt_basic` 页面](https://tushare.pro/document/2?doc_id=158)写 5000 积分，[权限总表](https://tushare.pro/document/1?doc_id=108)写 2000 起；[`opt_daily` 页面](https://tushare.pro/document/2?doc_id=159)写 2000 积分，[权限总表](https://tushare.pro/document/1?doc_id=108)写 5000 起。以账号权限中心和实际官方答复为准，不能据其中一个页面承诺可用。
- [Tushare 数据服务协议](https://tushare.pro/document/1?doc_id=405)公开文本把服务许可表述为个人、不可转让、非商业、仅供个人查看使用，并禁止将本人账号提供给他人使用。**据此推断**，普通个人 Token 不足以直接支持本项目计划的企业系统、多用户、数据留存、向外部 LLM 传输和报告再分发；是否可通过机构协议或单独许可覆盖这些用途，须由 Tushare 书面确认。[用户协议](https://tushare.pro/document/1?doc_id=409)也强调账号仅限本人使用，且数据准确性、及时性与完整性不作保证。
- [积分频次表](https://tushare.pro/document/1?doc_id=290)对公司机构另列收费，进一步说明项目主体和许可类型应先确定。购买积分或取得 Token 不等于取得上述用途的授权。

## 建议的最小核查顺序

1. **先不传 Token**。用户可在自己的 Tushare 账户中查看积分及 `stock_basic`、`stock_company`、`fut_basic`、`fut_daily`、`opt_basic`、`opt_daily`、`anns_d` 的实际权限状态，只提供权限名称和是否可用的结果，不提供密钥。
2. 向 Tushare 确认该 Token 所属个人/机构许可是否允许本项目的自动读取、项目内缓存、冻结输入复算、报告展示/导出和向外部模型传输；若不允许，询问机构授权途径。答复应保存适用范围和版本，不把网页可访问当授权。
3. 仅在得到适用许可后，以获准方式配置凭据并用最小请求核验 `301358.SZ` 的主体字段及 `LC` 期货合约/日行情是否确有数据；检查单位、时点、缺失和与官方来源的一致性。只记录必要的字段和运行结果，不将 Token 打印到日志。
4. 对碳酸锂期权单独测试 `GFEX`/实际代码覆盖；缺数据或许可时保持 `VALUATION_SUSPENDED`，不以其他商品期权推算替代。

**总体判断**：Tushare 有望降低上市公司身份索引与广期所期货日行情的接入难度；公告需独立权限，广期所期权覆盖未获官方文档确认。最大的门槛是项目使用许可与企业真实敞口，而不是能否取得一个 API key。即使期货行情可用，也不能从公开公司资料直接推出企业净敞口或实际套保效果。
