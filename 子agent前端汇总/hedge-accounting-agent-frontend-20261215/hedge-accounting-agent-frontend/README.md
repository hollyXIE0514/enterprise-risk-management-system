# 套期会计智能体 · 前端文件包

**用途：** 前端页面独立交付。没有构建步骤，原生 HTML/CSS/JS。  
**日期：** 2026-12-15

## 一、文件

```text
hedge-accounting-agent-frontend/
├── README.md
└── prototype/
    ├── index.html      # 页面外壳、导航、登录门
    ├── styles.css      # 全部样式
    ├── data.js         # 离线演示数据
    ├── api.js          # 登录、请求、下载封装
    ├── app.js          # 路由、页面渲染、交互
    └── README.md       # 原原型说明
```

## 二、离线看页面

直接双击：

```text
prototype/index.html
```

或者起一个静态服务器：

```bash
cd prototype
python3 -m http.server 8080
```

打开：

```text
http://127.0.0.1:8080/
```

离线模式：

- 使用 `data.js` 的演示数据
- 不需要后端
- 不需要登录
- 刷新会恢复初始数据

## 三、联调后端

前端用相对路径请求 `/api/*`，所以**在线模式需要与后端同源**。

启动本项目的后端后：

```bash
cd hedge-accounting-agent
./start.sh
# 或 ./start-defense.sh
```

后端会直接提供 `prototype/` 页面：

```text
http://127.0.0.1:8787/
```

演示账号密码均为 `demo1234`：

```text
chenke  会计
wangmin 复核
auditor 审计
admin   管理员
```

在线模式数据来自后端数据库，不再用 `data.js`。

## 四、单独部署前端时

如果前端放到另一个域名/端口，需要把 `/api/*` 反向代理到后端，例如 Nginx：

```nginx
location /api/ {
    proxy_pass http://127.0.0.1:8787;
}
location / {
    root /path/to/hedge-accounting-agent-frontend/prototype;
    try_files $uri $uri/ /index.html;
}
```

不要直接跨域调 `http://后端:8787/api`，当前前端没有配置 CORS。

## 五、页面路由

```text
#/dashboard                         工作台
#/exposures                         敞口池
#/relations                         套期关系
#/relation/H-2026-051               关系档案
#/relation/H-2026-051/effectiveness 有效性
#/relation/H-2026-051/accounting    会计处理（凭证/储备）
#/relation/H-2026-051/docs          文档与轨迹
#/close                             期末关账
#/quality                           数据质量
#/settings                          系统设置
#/audit                             审计轨迹
```

## 六、修改前端

改完刷新即可，没有 npm、没有打包：

- 颜色/布局：`styles.css`
- 页面/交互：`app.js`
- 接口地址/登录：`api.js`
- 离线演示数据：`data.js`
- 页面入口：`index.html`

注意：`data.js` 只影响离线模式；在线模式以后端数据为准。

## 七、当前限制

- 离线模式不保存修改
- 离线模式没有角色权限
- 在线模式必须与后端同源或做 `/api` 代理
- 没有 TypeScript、没有 React/Vue、没有构建工具
